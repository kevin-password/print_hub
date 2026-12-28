"""MTN MoMo Collections: ask a customer's phone to approve a payment, then mark the order paid when MTN says SUCCESSFUL.

All keys come from the server environment, never from the code or the database:
  MOMO_SUBSCRIPTION_KEY, MOMO_API_USER, MOMO_API_KEY   (from the MTN MoMo developer portal)
  MOMO_ENV = sandbox (default, no real money) or production
  Optional: MOMO_CURRENCY (EUR in sandbox, UGX live), MOMO_BASE_URL, MOMO_TARGET (mtnuganda live)
We never wait for MTN to call us: the page, the Telegram bot and the 5-minute pinger all ask MTN for the result,
and settling is safe to repeat (a request can only pay an order once).
"""
import base64
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)
EXPIRE_MINUTES = 30


def configured():
    return all(os.environ.get(k, '').strip() for k in ('MOMO_SUBSCRIPTION_KEY', 'MOMO_API_USER', 'MOMO_API_KEY'))


def sandbox():
    return os.environ.get('MOMO_ENV', 'sandbox').strip().lower() != 'production'


def currency():
    return os.environ.get('MOMO_CURRENCY', '').strip() or ('EUR' if sandbox() else 'UGX')


def _base():
    return (os.environ.get('MOMO_BASE_URL', '').strip().rstrip('/')
            or ('https://sandbox.momodeveloper.mtn.com' if sandbox() else 'https://proddomain.momoapi.mtn.com'))


def _target():
    return 'sandbox' if sandbox() else (os.environ.get('MOMO_TARGET', '').strip() or 'mtnuganda')


def _http(method, url, headers, body=None):
    """One call to MTN. Returns (status_code, decoded_json_or_{})."""
    data = json.dumps(body).encode() if body is not None else (b'' if method == 'POST' else None)
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b'{}')
        except Exception:
            return exc.code, {}
    except Exception as exc:
        logger.warning('MoMo call failed: %s', exc)
        return 0, {}


def _key():
    return os.environ['MOMO_SUBSCRIPTION_KEY'].strip()


def _token():
    tok = cache.get('momo_token')
    if tok:
        return tok
    basic = base64.b64encode(f"{os.environ['MOMO_API_USER'].strip()}:{os.environ['MOMO_API_KEY'].strip()}".encode()).decode()
    code, body = _http('POST', f'{_base()}/collection/token/', {'Authorization': f'Basic {basic}', 'Ocp-Apim-Subscription-Key': _key(), 'Content-Length': '0'})
    tok = body.get('access_token') if code == 200 else None
    if tok:
        cache.set('momo_token', tok, max(60, int(body.get('expires_in', 3600)) - 120))
    return tok


def _headers(tok, ref=None):
    h = {'Authorization': f'Bearer {tok}', 'X-Target-Environment': _target(), 'Ocp-Apim-Subscription-Key': _key(), 'Content-Type': 'application/json'}
    if ref:
        h['X-Reference-Id'] = ref
    return h


def msisdn(raw):
    d = ''.join(ch for ch in str(raw or '') if ch.isdigit())
    if d.startswith('0') and len(d) == 10:
        d = '256' + d[1:]
    elif len(d) == 9:
        d = '256' + d
    return d if (sandbox() and 9 <= len(d) <= 15) or (len(d) == 12 and d.startswith('256')) else ''


def start(order, user, phone):
    """Sends the prompt. Returns (MomoRequest, None) or (None, message for the customer)."""
    from .models import MomoRequest
    number = msisdn(phone)
    if not number:
        return None, 'Please enter a valid MTN number, like 0771234567.'
    tok = _token()
    if not tok:
        return None, 'MTN could not be reached right now. Please try again, or pay with the manual method.'
    ref = str(uuid.uuid4())
    amount = Decimal(order.total_price)
    code, _ = _http('POST', f'{_base()}/collection/v1_0/requesttopay', _headers(tok, ref), {
        'amount': str(int(amount)), 'currency': currency(), 'externalId': str(order.id),
        'payer': {'partyIdType': 'MSISDN', 'partyId': number},
        'payerMessage': f'PrintHub order {order.id}', 'payeeNote': f'Order {order.id}'})
    if code != 202:
        logger.warning('MoMo requesttopay refused with %s for order %s', code, order.id)
        return None, 'MTN did not accept the request. Check the number, or pay with the manual method.'
    return MomoRequest.objects.create(ref=ref, order=order, user=user, amount=amount, phone=number), None


def _fail(req, reason):
    req.status, req.reason = 'failed', str(reason)[:120]
    req.save(update_fields=['status', 'reason'])


def settle(req):
    """Marks the order paid. Safe to call twice: only the first call on a pending request does anything."""
    from payments.models import Payment
    from orders.models import Order
    from .views_payments import _approve
    with transaction.atomic():
        r = type(req).objects.select_for_update().get(pk=req.pk)
        if r.status != 'pending':
            req.status, req.reason = r.status, r.reason
            return
        order = Order.objects.select_for_update().select_related('client').get(pk=r.order_id)
        if order.status != 'pending':
            r.status, r.reason = 'successful', 'order was already paid: check for a double payment'
            r.save(update_fields=['status', 'reason'])
            from .audit import audit
            audit(None, 'momo.double_payment', f'order #{order.id}', f'MoMo {r.ref} succeeded but the order was already {order.status}')
            req.status, req.reason = r.status, r.reason
            return
        p = Payment.objects.create(order=order, user=r.user, amount=order.total_price, payment_method='mtn', payment_type='full',
                                   customer_phone=r.phone, customer_name=r.user.get_full_name() or r.user.username,
                                   transaction_id=f'MOMO-{r.ref.upper()}', transaction_message='Paid with an MTN MoMo prompt, confirmed by MTN.',
                                   status='pending')
        if not _approve(p, None):
            transaction.set_rollback(True)
            return
        r.status = 'successful'
        r.save(update_fields=['status'])
        req.status = 'successful'


def check(req):
    """Asks MTN how a pending request is going and acts on the answer."""
    if req.status != 'pending':
        return req.status
    tok = _token()
    if not tok:
        return req.status
    code, body = _http('GET', f'{_base()}/collection/v1_0/requesttopay/{req.ref}', _headers(tok))
    if code != 200:
        return req.status
    state = str(body.get('status', '')).upper()
    if state == 'SUCCESSFUL':
        try:
            paid = Decimal(str(body.get('amount', req.amount)))
        except InvalidOperation:
            paid = req.amount
        if paid < req.amount:
            _fail(req, f'MTN reported {paid}, not {req.amount}')
            logger.error('MoMo amount mismatch on %s', req.ref)
        else:
            settle(req)
    elif state == 'FAILED':
        _fail(req, body.get('reason') or 'declined')
    return req.status


def settle_pending():
    """Run by the pinger: finishes payments the customer approved after closing the page, and drops stale ones."""
    from .models import MomoRequest
    if not configured():
        return 0
    n = 0
    now = timezone.now()
    for req in MomoRequest.objects.filter(status='pending', created_at__gte=now - timedelta(hours=1)).order_by('created_at')[:20]:
        if check(req) != 'pending':
            n += 1
        elif req.created_at < now - timedelta(minutes=EXPIRE_MINUTES):
            _fail(req, 'timed out')
    return n


def watch(ref, seconds=150, every=5):
    """Background poll for the Telegram bot, so a client is told as soon as they approve."""
    def run():
        from django.db import connection
        from .models import MomoRequest
        try:
            end = time.time() + seconds
            while time.time() < end:
                time.sleep(every)
                req = MomoRequest.objects.filter(ref=ref).first()
                if not req or check(req) != 'pending':
                    break
        finally:
            connection.close()
    threading.Thread(target=run, daemon=True).start()

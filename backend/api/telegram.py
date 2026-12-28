"""Telegram alerts for admins and agents.

The bot token lives only in the server environment (TELEGRAM_BOT_TOKEN). Staff link their chat with a one-time code,
and stations or the admin team can link a group the same way. Buttons on the messages work only for linked staff.
"""
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import urllib.request
from html import escape

from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.utils import timezone

logger = logging.getLogger(__name__)
_bot = {}


def token():
    return os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()


def configured():
    return bool(token())


def webhook_secret():
    """Derived from the bot token, so there is nothing extra to configure."""
    return hashlib.sha256(('printhub-tg:' + token()).encode()).hexdigest()[:48]


def call(method, payload=None):
    """One Telegram Bot API call. Returns the decoded reply, or {'ok': False, ...} on any failure."""
    if not configured():
        return {'ok': False, 'description': 'not configured'}
    try:
        req = urllib.request.Request(f'https://api.telegram.org/bot{token()}/{method}', method='POST',
                                     data=json.dumps(payload or {}).encode(), headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read() or b'{}')
        except Exception:
            return {'ok': False, 'description': f'HTTP {exc.code}'}
    except Exception as exc:
        logger.warning('Telegram call %s failed: %s', method, exc)
        return {'ok': False, 'description': str(exc)}


def bot_username():
    if 'name' not in _bot:
        r = call('getMe')
        _bot['name'] = (r.get('result') or {}).get('username', '') if r.get('ok') else ''
    return _bot['name']


def send(chat_id, text, buttons=None, markup=None):
    payload = {'chat_id': chat_id, 'text': text[:3800], 'parse_mode': 'HTML', 'disable_web_page_preview': True}
    if markup:
        payload['reply_markup'] = markup
    elif buttons:
        payload['reply_markup'] = {'inline_keyboard': buttons}
    r = call('sendMessage', payload)
    if not r.get('ok') and r.get('error_code') in (403, 400) and 'chat not found' in str(r.get('description', '')).lower():
        _forget_chat(chat_id)
    elif not r.get('ok') and r.get('error_code') == 403:      # the person blocked the bot
        _forget_chat(chat_id)
    return r


def edit(chat_id, message_id, text, buttons=None):
    return call('editMessageText', {'chat_id': chat_id, 'message_id': message_id, 'text': text[:3800], 'parse_mode': 'HTML',
                                    'disable_web_page_preview': True, 'reply_markup': {'inline_keyboard': buttons or []}})


def download(file_id, limit=10 * 1024 * 1024):
    """Fetches a file a person sent to the bot. Returns bytes, or None if it is missing or too big."""
    r = call('getFile', {'file_id': file_id})
    path = (r.get('result') or {}).get('file_path') if r.get('ok') else None
    if not path:
        return None
    try:
        with urllib.request.urlopen(f'https://api.telegram.org/file/bot{token()}/{path}', timeout=30) as resp:
            data = resp.read(limit + 1)
        return data if len(data) <= limit else None
    except Exception as exc:
        logger.warning('Telegram download failed: %s', exc)
        return None


def send_document(chat_id, filename, data, caption=''):
    """Uploads a file into a chat (multipart). Returns Telegram's reply."""
    if not configured():
        return {'ok': False, 'description': 'not configured'}
    boundary = secrets.token_hex(16)
    safe = ''.join(ch for ch in filename if ch.isalnum() or ch in '._- ')[:100] or 'file'
    parts = []
    for k, v in (('chat_id', str(chat_id)), ('caption', caption[:900]), ('parse_mode', 'HTML')):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{safe}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode())
    body = b''.join(parts) + data + f'\r\n--{boundary}--\r\n'.encode()
    try:
        req = urllib.request.Request(f'https://api.telegram.org/bot{token()}/sendDocument', data=body, method='POST',
                                     headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b'{}')
    except Exception as exc:
        logger.warning('Telegram sendDocument failed: %s', exc)
        return {'ok': False, 'description': str(exc)}


def _forget_chat(chat_id):
    from .models import TelegramChat, TelegramLink
    TelegramLink.objects.filter(chat_id=chat_id).delete()
    TelegramChat.objects.filter(chat_id=chat_id).delete()


def _background(fn, *args):
    if os.environ.get('TELEGRAM_SYNC') == '1':      # tests run it inline
        fn(*args)
        return
    transaction.on_commit(lambda: threading.Thread(target=fn, args=args, daemon=True).start())


# ------------------------------------------------------------------ recipients

def _chats_for(kind, station_id=None):
    """Chat ids to notify: linked groups first, then linked individuals."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q
    from .models import TelegramChat, TelegramLink
    User = get_user_model()
    ids = []
    if kind == 'admin':
        ids += list(TelegramChat.objects.filter(kind='admin').values_list('chat_id', flat=True))
        ids += list(TelegramLink.objects.filter(Q(user__role='admin') | Q(user__is_superuser=True), user__is_active=True, muted=False).values_list('chat_id', flat=True))
    else:
        groups = list(TelegramChat.objects.filter(kind='station', station_id=station_id).values_list('chat_id', flat=True))
        ids += groups
        if not groups:     # no group for this station: message its linked agents one by one
            ids += list(TelegramLink.objects.filter(user__role='agent', user__station_id=station_id, user__is_active=True, muted=False).values_list('chat_id', flat=True))
        if not ids:        # nobody linked at all: the admins hear about it instead
            return _chats_for('admin')
    return list(dict.fromkeys(ids))


def _fan_out(chat_ids, text, buttons=None):
    for cid in chat_ids:
        send(cid, text, buttons)


# ------------------------------------------------------------------ the alerts

def _money(n):
    return f'UGX {int(n):,}'


def announce_order_paid(order_id):
    from orders.models import Order
    o = Order.objects.select_related('client', 'station', 'delivery_zone').filter(pk=order_id).first()
    if not o or o.status != 'paid':
        return
    where = f'Delivery: {o.delivery_zone.name}' if o.delivery_type == 'delivery' and o.delivery_zone else (f'Collect at {o.station.name}' if o.station else 'No station')
    text = (f'🖨️ <b>New paid order #{o.id}</b>\n{escape(o.file_name)}\n'
            f'{o.copies} × {o.page_count} pages · {"Colour" if o.is_color else "Black &amp; white"}'
            f'{" · 2-sided" if o.is_double_sided else ""}{" · Spiral binding" if o.binding == "spiral" else ""} · {escape(o.paper_size)}\n'
            f'{escape(where)}\nTotal {_money(o.total_price)}')
    _fan_out(_chats_for('station', o.station_id), text, [[{'text': '▶️ Start printing', 'callback_data': f'o:printing:{o.id}'}], [{'text': '📄 Get the file', 'callback_data': f'd:file:{o.id}'}]])


def announce_payment_pending(payment_id):
    from payments.models import Payment
    p = Payment.objects.select_related('user', 'order').filter(pk=payment_id).first()
    if not p or p.status != 'pending':
        return
    text = (f'💰 <b>Payment to check</b> · order #{p.order_id}\n{_money(p.amount)} by {escape(p.get_payment_method_display())}\n'
            f'From {escape(p.customer_name or p.user.username)} ({escape(p.customer_phone or "")})\nTransaction <code>{escape(p.transaction_id or "")}</code>')
    _fan_out(_chats_for('admin'), text, [[{'text': '✅ Approve', 'callback_data': f'p:approve:{p.id}'}, {'text': '❌ Reject', 'callback_data': f'p:reject:{p.id}'}]])


def announce_issue(issue_id):
    from .models import OrderIssue
    from .views_more import ISSUE_KINDS
    i = OrderIssue.objects.select_related('order', 'user').filter(pk=issue_id).first()
    if not i:
        return
    text = (f'⚠️ <b>Problem reported</b> · order #{i.order_id}\n{escape(ISSUE_KINDS.get(i.kind, i.kind))}\n'
            f'{escape(i.message or "")}\nFrom {escape(i.user.username)}')
    _fan_out(_chats_for('admin'), text)


# ------------------------------------------------------------------ signals

def _remember_status(sender, instance, **kwargs):
    # The order code saves an order again inside its own save, so only the FIRST status we see counts.
    if not hasattr(instance, '_tg_first_old'):
        instance._tg_first_old = sender.objects.filter(pk=instance.pk).values_list('status', flat=True).first() if instance.pk else None


def _order_saved(sender, instance, created, **kwargs):
    if not configured():
        return
    old = getattr(instance, '_tg_first_old', None)
    flag = f'_tg_sent_{instance.status}'
    if instance.status == old or getattr(instance, flag, False):
        return
    setattr(instance, flag, True)
    if instance.status == 'paid':
        _background(announce_order_paid, instance.pk)
    if instance.status in ('paid', 'ready'):
        _background(tell_client, instance.pk, instance.status)


def tell_client(order_id, status):
    """Lets a client who joined the bot know their payment arrived or their order is ready."""
    from api.utils import pickup_code
    from orders.models import Order
    from .models import TelegramLink
    o = Order.objects.select_related('client', 'station').filter(pk=order_id).first()
    link = TelegramLink.objects.filter(user=o.client, muted=False).first() if o else None
    if not o or not link or o.status != status:
        return
    if status == 'paid':
        send(link.chat_id, f'✅ Payment received for order <b>#{o.id}</b>. I will message you when it is ready.')
    else:
        where = f' at {escape(o.station.name)}' if o.station else ''
        send(link.chat_id, f'📦 Order <b>#{o.id}</b> is ready{where}.\nPickup code: <code>{pickup_code(o)}</code>')


def _notification_saved(sender, instance, created, **kwargs):
    """Every in-app notification is copied to the person's Telegram, if they joined. Ready and paid notices have richer messages of their own."""
    if created and configured() and instance.notification_type not in ('order_ready', 'payment_approved') \
            and not instance.title.lower().startswith('order ready'):
        _background(mirror_notification, instance.pk)


def mirror_notification(notification_id):
    from django.conf import settings
    from notifications.models import Notification
    from .models import TelegramLink
    n = Notification.objects.filter(pk=notification_id).first()
    link = TelegramLink.objects.filter(user_id=n.user_id, muted=False).first() if n else None
    if not link:
        return
    base = str(getattr(settings, 'SITE_URL', '')).rstrip('/')
    buttons = None
    if n.link and base.startswith('https://'):
        buttons = [[{'text': 'Open in PrintHub', 'url': base + (n.link if n.link.startswith('/') else '/' + n.link)}]]
    send(link.chat_id, f'🔔 <b>{escape(n.title)}</b>\n{escape(n.message)}', buttons)


def _payment_saved(sender, instance, created, **kwargs):
    if configured() and created and instance.status == 'pending':
        _background(announce_payment_pending, instance.pk)


def _issue_saved(sender, instance, created, **kwargs):
    if configured() and created:
        _background(announce_issue, instance.pk)


def connect():
    from orders.models import Order
    from payments.models import Payment
    from .models import OrderIssue
    pre_save.connect(_remember_status, sender=Order, dispatch_uid='api_tg_order_pre')
    post_save.connect(_order_saved, sender=Order, dispatch_uid='api_tg_order_post')
    post_save.connect(_payment_saved, sender=Payment, dispatch_uid='api_tg_payment_post')
    post_save.connect(_issue_saved, sender=OrderIssue, dispatch_uid='api_tg_issue_post')
    from notifications.models import Notification
    post_save.connect(_notification_saved, sender=Notification, dispatch_uid='api_tg_notification_post')


# ------------------------------------------------------------------ linking codes

def new_code(kind, ref_id=None):
    from datetime import timedelta
    from .models import TelegramCode
    TelegramCode.objects.filter(expires_at__lt=timezone.now()).delete()
    code = secrets.token_hex(3).upper()
    TelegramCode.objects.create(code=code, kind=kind, ref_id=ref_id, expires_at=timezone.now() + timedelta(minutes=15))
    return code


def use_code(code, kind):
    """Returns the code row if valid for this kind, and removes it so it works once."""
    from .models import TelegramCode
    row = TelegramCode.objects.filter(code=(code or '').strip().upper(), kind=kind, expires_at__gte=timezone.now()).first()
    if row:
        TelegramCode.objects.filter(pk=row.pk).delete()
    return row

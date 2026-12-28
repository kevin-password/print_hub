"""Wallet, problem reports, department invoices, wait estimates, weekly and agent reports."""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from finances.models import AgentEarning, Expense, MerchantSettings
from notifications.models import Notification
from orders.models import Order
from payments.models import Payment

from . import wallet
from .alerts import day_summary, send_daily_summary, stock_alerts
from .audit import audit
from . import care
from .models import Invoice, OrderIssue, TopUp, WalletTxn
from .permissions import IsAdminRole, IsStaffMember, is_admin, is_agent
from .utils import as_decimal, as_int, clean_text, money, normalize_ug_phone, paginated, sms_check
from .views_payments import _approve

User = get_user_model()


def _bad(msg, code=400, **extra):
    return Response({'detail': msg, **extra}, status=code)


def _notify(user, title, message, link=''):
    try:
        Notification.create_notification(user=user, notification_type='payment_approved', title=title, message=message, link=link)
    except Exception:
        pass


def _tell_admins(title, message, link):
    for a in User.objects.filter(Q(role='admin') | Q(is_superuser=True), is_active=True)[:20]:
        try:
            Notification.create_notification(user=a, notification_type='order_status', title=title, message=message, link=link)
        except Exception:
            pass


# ------------------------------------------------------------------ wallet

def _topup_payload(t):
    return {'id': t.id, 'amount': money(t.amount), 'payment_method': t.payment_method, 'status': t.status, 'reason': t.reason,
            'transaction_id': t.transaction_id, 'created_at': t.created_at, 'user': t.user.username,
            'sms_check': sms_check(t)}


def _credit_topup(t, by):
    """Credit a pending top-up exactly once. The caller holds a row lock on the top-up."""
    if t.status != 'pending':
        return False
    t.status, t.decided_by, t.decided_at = 'approved', by, timezone.now()
    t.save(update_fields=['status', 'decided_by', 'decided_at'])
    wallet.credit(t.user, t.amount, 'topup', f'topup-{t.id}', f'Top-up {t.transaction_id}')
    _notify(t.user, 'Wallet topped up', f'UGX {int(t.amount):,} was added to your wallet.', '/wallet')
    return True


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def wallet_summary(request):
    u = request.user
    merchants = [{'method': m, 'phone': s.merchant_phone, 'name': s.merchant_name}
                 for m in ('mtn', 'airtel') for s in [MerchantSettings.get_merchant(m)] if s]
    return Response({
        'balance': money(wallet.balance(u)),
        'history': [{'id': x.id, 'amount': money(x.amount), 'kind': x.kind, 'note': x.note, 'created_at': x.created_at} for x in WalletTxn.objects.filter(user=u)[:30]],
        'pending_topups': [_topup_payload(t) for t in TopUp.objects.filter(user=u, status='pending')],
        'merchants': merchants,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def wallet_topup(request):
    d = request.data
    method = d.get('payment_method')
    amount = as_decimal(d.get('amount'))
    tx = clean_text(d.get('transaction_id'), 100).upper()
    msg = clean_text(d.get('transaction_message'), 2000)
    phone = clean_text(d.get('customer_phone'), 20)
    errors = {}
    if method not in ('mtn', 'airtel'):
        errors['payment_method'] = 'Choose MTN or Airtel.'
    if amount is None or amount < 500 or amount > 1000000:
        errors['amount'] = 'Enter an amount between UGX 500 and UGX 1,000,000.'
    if not tx:
        errors['transaction_id'] = 'Enter the transaction ID.'
    if not msg:
        errors['transaction_message'] = 'Paste the confirmation SMS.'
    if not phone:
        errors['customer_phone'] = 'Enter your phone number.'
    if errors:
        return _bad('Please correct the highlighted fields.', errors=errors)
    merchant = MerchantSettings.get_merchant(method)
    if not merchant:
        return _bad(f'{method.upper()} is not set up yet. Please contact support.', 503)
    if (Payment.objects.filter(transaction_id=tx).exclude(status__in=['rejected', 'failed', 'expired']).exists()
            or TopUp.objects.filter(transaction_id=tx).exclude(status='rejected').exists()):
        return _bad('This transaction ID has already been used.', errors={'transaction_id': 'Already used.'})
    if TopUp.objects.filter(user=request.user, status='pending').count() >= 3:
        return _bad('You already have top-ups waiting for approval.', 409)
    t = TopUp.objects.create(user=request.user, amount=amount, payment_method=method, customer_phone=normalize_ug_phone(phone),
                             transaction_id=tx, transaction_message=msg, merchant_phone=merchant.merchant_phone, merchant_name=merchant.merchant_name)
    auto = False
    try:
        chk = sms_check(t)
        if (getattr(settings, 'PAYMENT_AUTO_APPROVE', True) and amount <= getattr(settings, 'PAYMENT_AUTO_APPROVE_MAX', 100000)
                and chk and chk['verdict'] == 'match' and chk['to_ok'] is True):
            with transaction.atomic():
                locked = TopUp.objects.select_for_update(of=('self',)).select_related('user').get(pk=t.pk)
                auto = _credit_topup(locked, None)
            if auto:
                audit(None, 'wallet.auto_topup', f'topup #{t.pk}', f'{amount} UGX for {request.user.username}')
    except Exception:
        auto = False
    bal = money(wallet.balance(request.user))
    if auto:
        return Response({'detail': 'Top-up confirmed. Your wallet is updated.', 'balance': bal}, status=201)
    _tell_admins('Wallet top-up awaiting approval', f'{request.user.username} sent UGX {int(amount):,} ({tx}).', '/admin/finance')
    return Response({'detail': 'Top-up submitted. An administrator will confirm it shortly.', 'balance': bal}, status=201)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def pay_with_wallet(request, order_id):
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=request.user.pk)
        order = Order.objects.select_for_update().filter(pk=order_id, client=user).first()
        if not order:
            return _bad('Order not found.', 404)
        if order.status != 'pending':
            return _bad(f'This order is already {order.get_status_display().lower()}.', 409)
        if Payment.objects.filter(order=order, status='pending').exists():
            return _bad('This order has a payment waiting for approval.', 409)
        total = Decimal(order.total_price)
        bal = wallet.balance(user)
        if bal < total:
            return _bad(f'Your wallet has UGX {int(bal):,}. You need UGX {int(total - bal):,} more.', 402, short_by=money(total - bal))
        p = Payment.objects.create(order=order, user=user, amount=total, payment_method='wallet', payment_type='full',
                                   customer_phone=user.phone_number or '', customer_name=user.get_full_name() or user.username,
                                   transaction_id=f'WALLET-{order.id}-{int(timezone.now().timestamp())}',
                                   transaction_message='Paid from wallet', status='pending')
        if not _approve(p, None):
            transaction.set_rollback(True)
            return _bad('Could not complete the payment.', 500)
        wallet.credit(user, -total, 'spend', f'order-{order.id}', f'Order #{order.id}')
        gave = care.take_roundup(user, order, request.data.get('roundup'))
    msg = f'Paid UGX {int(total):,} from your wallet. Order #{order.id} is now paid.'
    if gave:
        msg += f' Thank you for giving UGX {int(gave):,} to the children.'
    return Response({'detail': msg, 'balance': money(wallet.balance(user)), 'roundup': money(gave)})


@api_view(['GET'])
@permission_classes([IsAdminRole])
def topup_list(request):
    qs = TopUp.objects.select_related('user')
    st = request.query_params.get('status') or 'pending'
    if st != 'all':
        qs = qs.filter(status=st)
    return paginated(request, qs, _topup_payload)


@api_view(['POST'])
@permission_classes([IsAdminRole])
def topup_action(request, topup_id):
    action = request.data.get('action')
    with transaction.atomic():
        t = TopUp.objects.select_for_update(of=('self',)).select_related('user').filter(pk=topup_id).first()
        if not t:
            return _bad('Top-up not found.', 404)
        if t.status != 'pending':
            return _bad('This top-up was already handled.', 409)
        if action == 'approve':
            _credit_topup(t, request.user)
            audit(request.user, 'wallet.topup_approve', f'topup #{t.pk}', f'{t.amount} UGX for {t.user.username}')
            return Response({'detail': f'Added UGX {int(t.amount):,} to {t.user.username}.'})
        if action == 'reject':
            reason = clean_text(request.data.get('reason'), 200)
            if not reason:
                return _bad('Please give a reason.')
            t.status, t.reason, t.decided_by, t.decided_at = 'rejected', reason, request.user, timezone.now()
            t.save()
            _notify(t.user, 'Top-up not confirmed', f'Your top-up was not confirmed: {reason}', '/wallet')
            audit(request.user, 'wallet.topup_reject', f'topup #{t.pk}', reason)
            return Response({'detail': 'Top-up rejected.'})
    return _bad('Unknown action.')


# ------------------------------------------------------------------ problem reports

ISSUE_KINDS = {'blurry': 'Print is blurry or faint', 'missing': 'Pages are missing', 'wrong': 'Wrong settings or pages',
               'damaged': 'Paper is damaged', 'other': 'Something else'}


def _issue_payload(i, staff=False):
    d = {'id': i.id, 'order_id': i.order_id, 'kind': i.kind, 'kind_display': ISSUE_KINDS.get(i.kind, i.kind), 'message': i.message,
         'status': i.status, 'response': i.response, 'credit': money(i.credit), 'created_at': i.created_at, 'resolved_at': i.resolved_at}
    if staff:
        d.update({'client': i.user.username, 'phone': i.user.phone_number or '', 'file_name': i.order.file_name, 'order_total': money(i.order.total_price)})
    return d


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def order_issues(request, order_id):
    order = Order.objects.filter(pk=order_id).first()
    if not order or (order.client_id != request.user.id and not (is_admin(request.user) or is_agent(request.user))):
        return _bad('Order not found.', 404)
    if request.method == 'GET':
        return Response({'kinds': ISSUE_KINDS, 'issues': [_issue_payload(i) for i in order.issues.all()]})
    if order.client_id != request.user.id:
        return _bad('Only the client can report a problem.', 403)
    if order.status not in ('ready', 'collected'):
        return _bad('You can report a problem once the order is ready.', 409)
    ref = order.collected_at or order.ready_at
    if ref and timezone.now() - ref > timedelta(days=7):
        return _bad('Problems must be reported within 7 days.', 409)
    if order.issues.filter(status='open').exists():
        return _bad('You already reported a problem on this order. We are looking at it.', 409)
    kind = request.data.get('kind')
    if kind not in ISSUE_KINDS:
        return _bad('Choose what went wrong.', errors={'kind': 'Required.'})
    issue = OrderIssue.objects.create(order=order, user=request.user, kind=kind, message=clean_text(request.data.get('message'), 1000))
    _tell_admins('Problem reported', f'Order #{order.id}: {ISSUE_KINDS[kind]}.', '/issues')
    return Response({'detail': 'Thank you. We will look into it and reply here.', 'issue': _issue_payload(issue)}, status=201)


@api_view(['GET'])
@permission_classes([IsStaffMember])
def issue_list(request):
    qs = OrderIssue.objects.select_related('order', 'user')
    if not is_admin(request.user):
        qs = qs.filter(order__station_id=request.user.station_id)
    st = request.query_params.get('status') or 'open'
    if st != 'all':
        qs = qs.filter(status=st)
    return paginated(request, qs, lambda i: _issue_payload(i, staff=True))


@api_view(['POST'])
@permission_classes([IsAdminRole])
def issue_action(request, issue_id):
    action = request.data.get('action')
    response = clean_text(request.data.get('response'), 300)
    credit = as_decimal(request.data.get('credit'), Decimal('0')) or Decimal('0')
    with transaction.atomic():
        i = OrderIssue.objects.select_for_update(of=('self',)).select_related('order', 'user').filter(pk=issue_id).first()
        if not i:
            return _bad('Report not found.', 404)
        if i.status != 'open':
            return _bad('This report was already handled.', 409)
        if action not in ('resolve', 'reject'):
            return _bad('Unknown action.')
        if not response:
            return _bad('Write a short reply for the client.')
        if credit < 0 or credit > i.order.total_price:
            return _bad('Credit cannot be more than the order total.')
        i.status = 'resolved' if action == 'resolve' else 'rejected'
        i.response, i.handled_by, i.resolved_at = response, request.user, timezone.now()
        i.credit = credit if action == 'resolve' else Decimal('0')
        i.save()
        if i.credit > 0:
            wallet.credit(i.user, i.credit, 'refund', f'issue-{i.id}', f'Refund for order #{i.order_id}')
        _notify(i.user, 'About your reported problem', response + (f' UGX {int(i.credit):,} was added to your wallet.' if i.credit > 0 else ''), f'/orders/{i.order_id}')
        audit(request.user, f'issue.{i.status}', f'order #{i.order_id}', f'credit {i.credit}')
    return Response({'detail': 'Saved. The client was told.'})


# ------------------------------------------------------------------ department invoices

def _invoice_payload(v):
    o = v.order
    return {'id': v.id, 'order_id': o.id, 'file_name': o.file_name, 'total': money(o.total_price), 'department': v.department, 'contact': v.contact,
            'note': v.note, 'status': v.status, 'requested_by': v.requested_by.username, 'created_at': v.created_at, 'settled_at': v.settled_at}


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def order_invoice(request, order_id):
    order = Order.objects.filter(pk=order_id, client=request.user).first()
    if not order:
        return _bad('Order not found.', 404)
    existing = Invoice.objects.filter(order=order).first()
    if request.method == 'GET':
        return Response({'invoice': _invoice_payload(existing) if existing else None})
    if order.status != 'pending':
        return _bad('Only an unpaid order can be billed to a department.', 409)
    if existing and existing.status != 'rejected':
        return _bad('A bill request already exists for this order.', 409)
    dept = clean_text(request.data.get('department'), 120)
    if not dept:
        return _bad('Enter the department name.', errors={'department': 'Required.'})
    if existing:
        existing.delete()
    v = Invoice.objects.create(order=order, requested_by=request.user, department=dept,
                               contact=clean_text(request.data.get('contact'), 120), note=clean_text(request.data.get('note'), 300))
    _tell_admins('Department bill requested', f'Order #{order.id} for {dept}.', '/admin/finance')
    return Response({'detail': 'Request sent. The order starts printing once an administrator approves it.', 'invoice': _invoice_payload(v)}, status=201)


@api_view(['GET'])
@permission_classes([IsAdminRole])
def invoice_list(request):
    st = request.query_params.get('status') or 'open'
    qs = Invoice.objects.select_related('order', 'requested_by')
    if st == 'open':
        qs = qs.filter(status__in=['requested', 'approved'])
    elif st != 'all':
        qs = qs.filter(status=st)
    owed = Invoice.objects.filter(status='approved').aggregate(t=Sum('order__total_price'))['t']
    resp = paginated(request, qs, _invoice_payload)
    resp.data['outstanding'] = money(owed)
    return resp


@api_view(['POST'])
@permission_classes([IsAdminRole])
def invoice_action(request, invoice_id):
    action = request.data.get('action')
    with transaction.atomic():
        v = Invoice.objects.select_for_update(of=('self',)).select_related('order', 'requested_by').filter(pk=invoice_id).first()
        if not v:
            return _bad('Invoice not found.', 404)
        o = v.order
        now = timezone.now()
        if action == 'approve' and v.status == 'requested':
            if o.status != 'pending':
                return _bad('The order is no longer unpaid.', 409)
            p = Payment.objects.create(order=o, user=v.requested_by, amount=o.total_price, payment_method='invoice', payment_type='full',
                                       customer_name=v.department, transaction_id=f'INV-{v.id}', transaction_message=f'Billed to {v.department}', status='pending')
            if not _approve(p, request.user):
                transaction.set_rollback(True)
                return _bad('Could not approve this invoice.', 500)
            v.status, v.decided_at = 'approved', now
        elif action == 'reject' and v.status == 'requested':
            v.status, v.decided_at = 'rejected', now
            _notify(v.requested_by, 'Department bill declined', f'Order #{o.id} was not approved for billing. You can pay by mobile money instead.', f'/orders/{o.id}/pay')
        elif action == 'settle' and v.status == 'approved':
            v.status, v.settled_at = 'settled', now
        else:
            return _bad('That action is not possible now.', 409)
        v.save()
        audit(request.user, f'invoice.{action}', f'order #{o.id}', v.department)
    return Response({'detail': 'Saved.'})


# ------------------------------------------------------------------ estimates and reports

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def wait_estimate(request):
    queue = Order.objects.filter(status__in=['paid', 'printing']).count()
    since = timezone.now() - timedelta(days=14)
    done = [(o.ready_at - o.printing_at).total_seconds() / 60 for o in
            Order.objects.filter(ready_at__gte=since, printing_at__isnull=False).only('ready_at', 'printing_at')[:300]]
    done = [m for m in done if 0 < m < 240]
    per = min(max((sum(done) / len(done)) if done else 8, 3), 30)
    buckets = {}
    for o in Order.objects.filter(paid_at__gte=timezone.now() - timedelta(days=28)).only('paid_at')[:3000]:
        h = timezone.localtime(o.paid_at).hour
        if 8 <= h <= 19:
            buckets[h] = buckets.get(h, 0) + 1
    quiet = None
    if sum(buckets.values()) >= 20:
        h = min(range(8, 20), key=lambda x: buckets.get(x, 0))
        quiet = f'{h % 12 or 12} {"am" if h < 12 else "pm"}'
    return Response({'queue': queue, 'wait_minutes': int(round(queue * per)), 'quiet_hour': quiet})


def _late(o):
    return bool(o.ready_at and o.paid_at and o.ready_at - o.paid_at > timedelta(minutes=o.sla_minutes + o.postponed_minutes))


@api_view(['GET'])
@permission_classes([IsAdminRole])
def weekly_report(request):
    now = timezone.now()

    def block(a, b):
        pays = Payment.objects.filter(status='approved', approved_at__gte=a, approved_at__lt=b)
        orders = Order.objects.filter(created_at__gte=a, created_at__lt=b)
        done = list(Order.objects.filter(ready_at__gte=a, ready_at__lt=b, paid_at__isnull=False).only('ready_at', 'paid_at', 'sla_minutes', 'postponed_minutes'))
        late = sum(1 for o in done if _late(o))
        by_day = {}
        for p in pays.only('approved_at', 'amount'):
            k = timezone.localtime(p.approved_at).strftime('%a')
            by_day[k] = by_day.get(k, 0) + float(p.amount)
        return {'revenue': money(pays.aggregate(t=Sum('amount'))['t']), 'payments': pays.count(), 'orders': orders.count(),
                'collected': orders.filter(status='collected').count(), 'cancelled': orders.filter(status='cancelled').count(),
                'expenses': money(Expense.objects.filter(created_at__gte=a, created_at__lt=b).aggregate(t=Sum('amount'))['t']),
                'late_rate': round(100 * late / len(done)) if done else 0, 'best_day': max(by_day, key=by_day.get) if by_day else None,
                'finished': len(done)}
    this, last = block(now - timedelta(days=7), now), block(now - timedelta(days=14), now - timedelta(days=7))
    top = (AgentEarning.objects.filter(created_at__gte=now - timedelta(days=7)).values('agent__username')
           .annotate(n=Count('id'), commission=Sum('commission_amount')).order_by('-n')[:5])
    return Response({'this': this, 'last': last, 'stock': stock_alerts(),
                     'top_agents': [{'agent': t['agent__username'], 'orders': t['n'], 'commission': money(t['commission'])} for t in top]})


@api_view(['GET'])
@permission_classes([IsAdminRole])
def agent_performance(request):
    days = as_int(request.query_params.get('days'), 30, minimum=1, maximum=365)
    since = timezone.now() - timedelta(days=days)
    out = []
    for a in User.objects.filter(role='agent', is_active=True).select_related('station'):
        earn = AgentEarning.objects.filter(agent=a, created_at__gte=since)
        orders = list(Order.objects.filter(pk__in=list(earn.values_list('order_id', flat=True))).only('paid_at', 'ready_at', 'sla_minutes', 'postponed_minutes'))
        times = [(o.ready_at - o.paid_at).total_seconds() / 60 for o in orders if o.ready_at and o.paid_at]
        late = sum(1 for o in orders if _late(o))
        out.append({'id': a.id, 'agent': a.username, 'station': a.station.name if a.station else None, 'orders': len(orders),
                    'avg_minutes': round(sum(times) / len(times)) if times else None, 'late': late,
                    'late_rate': round(100 * late / len(times)) if times else 0, 'commission': money(earn.aggregate(t=Sum('commission_amount'))['t'])})
    out.sort(key=lambda r: -r['orders'])
    return Response({'days': days, 'agents': out})


@api_view(['GET', 'POST'])
@permission_classes([IsAdminRole])
def summary(request):
    if request.method == 'GET':
        return Response({'text': day_summary(), 'stock': stock_alerts()})
    sent, errors = send_daily_summary()
    return Response({'detail': f'Sent to {sent} admin(s) on WhatsApp.' if sent else (errors[0] if errors else 'No admin has a phone number.'), 'errors': errors, 'text': day_summary()})

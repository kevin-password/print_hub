"""Mobile-money (copy & pay) payment endpoints - client and administrator."""
import logging
import re
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from finances.models import MerchantSettings
from notifications.models import Notification
from orders.models import Order
from payments.models import Payment, PaymentMethod
from payments.views import send_payment_confirmation, send_payment_notification, send_payment_rejection
from .audit import audit
from .pagination import StandardPagination
from .permissions import IsAdminRole, is_staff_member
from .throttles import PaymentSubmitThrottle
from .utils import (as_int, build_timeline, clean_text, money, normalize_ug_phone, paginated, resolve_range, sms_check,
                    serialize_order, serialize_payment)

User = get_user_model()
logger = logging.getLogger(__name__)


def expiry_minutes():
    return int(getattr(settings, 'PAYMENT_EXPIRY_MINUTES', 30))


def _maybe_expire(payment):
    """Pending payments older than the expiry window expire (and cancel an unpaid order) - as in the original."""
    if payment.status == 'pending' and timezone.now() - payment.created_at > timedelta(minutes=expiry_minutes()):
        payment.mark_as_expired()
        payment.refresh_from_db()


def _bad(msg, code=400, **extra):
    return Response({'detail': msg, **extra}, status=code)


def _notify_admins_of_payment(payment):
    try:
        for admin in User.objects.filter(Q(role='admin') | Q(is_superuser=True), is_active=True)[:20]:
            Notification.create_notification(
                user=admin, notification_type='payment_pending', title='Payment awaiting approval',
                message=f'{payment.user.username} submitted {payment.amount:,.0f} UGX for Order #{payment.order_id} '
                        f'({payment.get_payment_method_display()}, {payment.transaction_id}).',
                link='/admin/payments')
    except Exception as exc:
        logger.warning('Admin payment notification failed: %s', exc)


# ------------------------------------------------------------------ client


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def merchants(request):
    items = {m.payment_method: m for m in MerchantSettings.objects.filter(is_active=True)}
    return Response({
        'merchants': [{'method': k, 'name': v.merchant_name, 'phone': v.merchant_phone,
                       'label': v.get_payment_method_display()} for k, v in items.items()],
        'configured': {'mtn': 'mtn' in items, 'airtel': 'airtel' in items},
        'expiry_minutes': expiry_minutes(),
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def submit_payment(request, order_id):
    throttle = PaymentSubmitThrottle()
    if not throttle.allow_request(request, None):
        return _bad('Too many payment submissions. Please wait and try again.', 429)

    try:
        order = Order.objects.select_related('delivery_zone', 'station').get(pk=order_id, client=request.user)
    except Order.DoesNotExist:
        return _bad('Order not found.', 404)
    if order.status != 'pending':
        return _bad(f'This order is already {order.get_status_display().lower()}.', 409)

    existing = Payment.objects.filter(order=order, status='pending').first()
    if existing:
        _maybe_expire(existing)
        if existing.status == 'pending':
            return Response({'detail': 'You have a pending payment waiting for approval.',
                             'payment': serialize_payment(existing, request.user)}, status=409)
        order.refresh_from_db()
        if order.status != 'pending':
            return _bad('This order has expired. Please place a new order.', 409)

    d = request.data
    method = d.get('payment_method')
    phone = clean_text(d.get('customer_phone'), 20)
    tx_id = clean_text(d.get('transaction_id'), 100)
    message = clean_text(d.get('transaction_message'), 2000)

    errors = {}
    if method not in ('mtn', 'airtel'):
        errors['payment_method'] = 'Please select a valid payment method.'
    if not phone:
        errors['customer_phone'] = 'Please enter your phone number.'
    if not tx_id:
        errors['transaction_id'] = 'Please enter the transaction ID.'
    if not message:
        errors['transaction_message'] = 'Please paste the transaction message for verification.'
    if errors:
        return _bad('Please correct the highlighted fields.', errors=errors)

    merchant = MerchantSettings.get_merchant(method)
    if not merchant:
        return _bad(f'{method.upper()} merchant not configured. Please contact support.', 503)

    tx_id = tx_id.upper()
    if Payment.objects.filter(transaction_id=tx_id).exclude(status__in=['rejected', 'failed', 'expired']).exists():
        return _bad('This transaction ID has already been submitted.', errors={'transaction_id': 'Already used.'})

    phone = normalize_ug_phone(phone)
    if not re.match(r'^\+?\d{9,15}$', phone):
        return _bad('Please enter a valid phone number.', errors={'customer_phone': 'Invalid phone number.'})

    try:
        with transaction.atomic():
            payment = Payment.objects.create(
                order=order, user=request.user, amount=order.total_price, payment_method=method,
                payment_type='full', customer_phone=phone,
                customer_name=request.user.get_full_name() or request.user.username,
                merchant_phone=merchant.merchant_phone, merchant_name=merchant.merchant_name,
                transaction_id=tx_id, transaction_message=message, status='pending',
                ip_address=request.META.get('REMOTE_ADDR'),
                user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
            )
            if str(d.get('save_method')).lower() in ('1', 'true', 'on', 'yes'):
                has_verified = PaymentMethod.objects.filter(user=request.user, is_verified=True).exists()
                PaymentMethod.objects.get_or_create(
                    user=request.user, phone_number=phone,
                    defaults={'payment_type': method, 'is_default': not has_verified})
    except Exception as exc:
        logger.error('Payment creation failed: %s', exc, exc_info=True)
        return _bad('An error occurred. Please try again.', 500)

    auto = _try_auto_approve(payment)
    if auto:
        payment.refresh_from_db()
        return Response({'detail': 'Payment confirmed automatically. Your order is now paid.',
                         'payment': serialize_payment(payment, request.user)}, status=201)
    send_payment_notification(payment)
    _notify_admins_of_payment(payment)
    return Response({'detail': 'Payment submitted successfully! Waiting for admin verification.',
                     'payment': serialize_payment(payment, request.user)}, status=201)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def payment_detail(request, payment_id):
    try:
        payment = Payment.objects.select_related('order', 'order__station', 'user', 'approved_by', 'rejected_by').get(pk=payment_id)
    except Payment.DoesNotExist:
        return _bad('Payment not found.', 404)
    if payment.user_id != request.user.id and not is_staff_member(request.user):
        return _bad('Access denied.', 403)
    _maybe_expire(payment)
    order = payment.order
    order.refresh_from_db()
    return Response({
        'payment': serialize_payment(payment, request.user, with_order=True),
        'order': serialize_order(order, request.user),
        'timeline': build_timeline(order),
        'estimated_ready_at': order.estimated_ready_at(),
        'related': [serialize_payment(p, request.user) for p in
                    Payment.objects.filter(order=order).exclude(pk=payment.pk).order_by('-created_at')],
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def payment_history(request):
    qs = Payment.objects.filter(user=request.user).select_related('order').order_by('-created_at')
    s = qs.aggregate(
        total_paid=Sum('amount', filter=Q(status='approved')),
        total_pending=Sum('amount', filter=Q(status='pending')),
        total_refunded=Sum('amount', filter=Q(status='refunded')),
        count=Count('id'))
    resp = paginated(request, qs, lambda p: serialize_payment(p, request.user, with_order=True))
    resp.data['summary'] = {k: money(v) if k != 'count' else v for k, v in s.items()}
    return resp


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def extract_transaction(request):
    """Pull transaction id / amount / sender out of a pasted MTN or Airtel SMS."""
    message = request.data.get('message', '') or ''
    method = request.data.get('payment_method', '')
    if not message:
        return _bad('No message provided')

    if method == 'mtn':
        patterns = [r'(?:Transaction\s*ID|Trans\s*ID|Txn\s*ID)[:\s]*([A-Z0-9]+)', r'\b(NP[A-Z0-9]+)\b']
    else:
        patterns = [r'(?:Ref|Reference|Transaction\s*ID)[:\s]*([A-Z0-9]+)', r'\b([A-Z]{2,}[0-9]{6,})\b']
    common = [r'\b([A-Z]{2,}[0-9]{6,})\b', r'\b([0-9]{10,})\b']

    transaction_id = amount = sender = None
    for pat in patterns + common:
        m = re.search(pat, message, re.IGNORECASE)
        if m:
            transaction_id = m.group(1).upper()
            break
    for pat in (r'(?:Amount|Amt|UGX)[:\s]*([\d,]+)', r'(?:UGX|UG\.?X\.?)\s*([\d,]+)'):
        m = re.search(pat, message, re.IGNORECASE)
        if m:
            try:
                amount = float(m.group(1).replace(',', ''))
            except ValueError:
                pass
            break
    for pat in (r'(?:From|Sender)[:\s]*([A-Za-z\s]+)', r'(?:paid by|sent by)\s*([A-Za-z\s]+)'):
        m = re.search(pat, message, re.IGNORECASE)
        if m:
            sender = m.group(1).strip()
            break
    return Response({'success': True, 'transaction_id': transaction_id, 'amount': amount, 'sender_name': sender,
                     'is_valid': bool(transaction_id and len(transaction_id) >= 6)})


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def saved_methods(request):
    if request.method == 'POST':
        ptype = request.data.get('payment_type')
        phone = re.sub(r'[^\d+]', '', request.data.get('phone_number', '') or '')
        if ptype not in ('mtn', 'airtel') or not phone:
            return _bad('Please provide payment type and phone number.')
        phone = normalize_ug_phone(phone)
        method, created = PaymentMethod.objects.get_or_create(
            user=request.user, phone_number=phone,
            defaults={'payment_type': ptype, 'is_default': str(request.data.get('is_default')).lower() in ('1', 'true', 'on')})
        return Response({'detail': 'Payment method saved.' if created else 'This payment method already exists.',
                         'created': created, **_method(method)}, status=201 if created else 200)
    return Response([_method(m) for m in PaymentMethod.objects.filter(user=request.user)])


def _method(m):
    return {'id': m.id, 'payment_type': m.payment_type, 'payment_type_display': m.get_payment_type_display(),
            'phone_number': m.phone_number, 'is_default': m.is_default, 'is_verified': m.is_verified}


@api_view(['POST', 'DELETE'])
@permission_classes([IsAuthenticated])
def saved_method_detail(request, method_id):
    try:
        m = PaymentMethod.objects.get(pk=method_id, user=request.user)
    except PaymentMethod.DoesNotExist:
        return _bad('Payment method not found.', 404)
    if request.method == 'DELETE':
        m.delete()
        return Response(status=204)
    m.is_default = True          # POST = make default
    m.save()
    return Response(_method(m))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def resubmit_payment(request, payment_id):
    try:
        old = Payment.objects.select_related('order').get(pk=payment_id, user=request.user, status__in=['rejected', 'failed'])
    except Payment.DoesNotExist:
        return _bad('Payment not found or cannot be resubmitted.', 404)
    if old.order.status != 'pending':
        return _bad('This order can no longer be paid.', 409)
    if Payment.objects.filter(order=old.order, status='pending').exists():
        return _bad('You already have a pending payment for this order.', 409)
    tx_id = clean_text(request.data.get('transaction_id') or old.transaction_id, 100).upper()
    new = Payment.objects.create(
        order=old.order, user=request.user, amount=old.amount, payment_method=old.payment_method,
        payment_type=old.payment_type, customer_phone=old.customer_phone, customer_name=old.customer_name,
        merchant_phone=old.merchant_phone, merchant_name=old.merchant_name, transaction_id=tx_id,
        transaction_message=clean_text(request.data.get('transaction_message') or old.transaction_message, 2000),
        status='pending', notes=f'Resubmitted from Payment #{old.id}')
    _notify_admins_of_payment(new)
    return Response({'detail': 'Payment resubmitted for verification.', 'payment': serialize_payment(new, request.user)}, status=201)


# ------------------------------------------------------------------ administrator


@api_view(['GET'])
@permission_classes([IsAdminRole])
def admin_payments(request):
    p = request.query_params
    status_filter = p.get('status', 'pending')
    method = p.get('method', '')
    date_key = p.get('date', 'week')
    search = (p.get('search') or '').strip()[:100]

    now = timezone.now()
    start = {
        'today': timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0),
        'week': now - timedelta(days=7),
        'month': now - timedelta(days=30),
        'all': None,
    }.get(date_key, now - timedelta(days=1))

    qs = Payment.objects.select_related('order', 'user', 'approved_by', 'rejected_by')
    if start:
        qs = qs.filter(created_at__gte=start)
    base = qs
    if status_filter and status_filter != 'all':
        qs = qs.filter(status=status_filter)
    if method in ('mtn', 'airtel'):
        qs = qs.filter(payment_method=method)
    if search:
        cond = (Q(transaction_id__icontains=search) | Q(customer_phone__icontains=search)
                | Q(user__username__icontains=search))
        if search.isdigit():
            cond |= Q(order__id=int(search))
        qs = qs.filter(cond)

    summary = base.aggregate(
        total_amount=Sum('amount'), total_count=Count('id'),
        approved_count=Count('id', filter=Q(status='approved')),
        pending_count=Count('id', filter=Q(status='pending')),
        rejected_count=Count('id', filter=Q(status='rejected')),
        refunded_count=Count('id', filter=Q(status='refunded')))
    summary['total_amount'] = money(summary['total_amount'])
    today = Payment.get_today_summary()
    today['total_amount'] = money(today['total_amount'])

    resp = paginated(request, qs.order_by('-created_at'),
                     lambda x: serialize_payment(x, request.user, with_order=True))
    resp.data['summary'] = summary
    resp.data['today'] = today
    resp.data['success_rate'] = round(Payment.get_success_rate(days=30), 1)
    resp.data['pending_total'] = Payment.get_pending_count()
    return resp


def _try_auto_approve(payment):
    """Approve at once when the pasted SMS matches transaction ID, amount and our merchant number or name.
    Off with PAYMENT_AUTO_APPROVE=0. Never raises: on any doubt the payment stays pending for an admin."""
    try:
        if not getattr(settings, 'PAYMENT_AUTO_APPROVE', True):
            return False
        if payment.amount > getattr(settings, 'PAYMENT_AUTO_APPROVE_MAX', 100000):
            return False
        chk = sms_check(payment)
        if not chk or chk['verdict'] != 'match' or chk['to_ok'] is not True:
            return False
        with transaction.atomic():
            fresh = Payment.objects.select_for_update(of=('self',)).select_related('order', 'user').get(pk=payment.pk)
            if not _approve(fresh, None):
                return False
        audit(None, 'payment.auto_approve', f'payment #{payment.pk}', f'order #{payment.order_id}, {payment.amount} UGX, SMS matched')
        return True
    except Exception as exc:
        logger.error('Auto-approve skipped for payment %s: %s', payment.pk, exc, exc_info=True)
        return False


def _approve(payment, admin):
    if not payment.approve(approved_by=admin):
        return False
    try:
        from . import care
        care.referral_pledge(payment)
    except Exception as exc:
        logger.warning('Care pledge failed: %s', exc)
    Notification.create_notification(
        user=payment.user, notification_type='payment_approved', title='Payment Approved',
        message=f'Your payment of {payment.amount} UGX for Order #{payment.order_id} has been approved.',
        link=f'/orders/{payment.order_id}')
    try:
        send_payment_confirmation(payment)
    except Exception as exc:
        logger.error('Failed to send confirmation email: %s', exc)
    return True


@api_view(['POST'])
@permission_classes([IsAdminRole])
def admin_payment_action(request, payment_id):
    action = request.data.get('action')
    reason = clean_text(request.data.get('reason'), 500)
    with transaction.atomic():
        try:
            payment = Payment.objects.select_for_update(of=('self',)).select_related('order', 'user').get(pk=payment_id)
        except Payment.DoesNotExist:
            return _bad('Payment not found.', 404)

        if action == 'approve':
            if not _approve(payment, request.user):
                return _bad('Could not approve this payment.')
            msg = f'Payment #{payment.id} approved! Order #{payment.order_id} is now paid.'
        elif action == 'reject':
            if not reason:
                return _bad('Please provide a reason for rejection.')
            if not payment.reject(rejected_by=request.user, reason=reason):
                return _bad('Could not reject this payment.')
            Notification.create_notification(
                user=payment.user, notification_type='payment_rejected', title='Payment Rejected',
                message=f'Your payment for Order #{payment.order_id} was not verified. Reason: {reason}',
                link=f'/orders/{payment.order_id}/pay')
            try:
                send_payment_rejection(payment)
            except Exception as exc:
                logger.error('Failed to send rejection email: %s', exc)
            msg = f'Payment #{payment.id} rejected. Customer will be notified.'
        elif action == 'refund':
            if not payment.refund(refunded_by=request.user, reason=reason):
                return _bad('Could not refund this payment.')
            msg = f'Payment #{payment.id} refunded.'
        else:
            return _bad('Unknown action.')
    payment.refresh_from_db()
    audit(request.user, f'payment.{action}', f'payment #{payment.id} (order #{payment.order_id})', reason or msg)
    return Response({'detail': msg, 'payment': serialize_payment(payment, request.user, with_order=True)})


@api_view(['POST'])
@permission_classes([IsAdminRole])
def admin_bulk_approve(request):
    ids = [i for i in (as_int(x) for x in (request.data.get('payment_ids') or [])) if i]
    if not ids:
        return _bad('No payments selected.')
    approved = 0
    for pid in ids:
        try:
            with transaction.atomic():
                p = Payment.objects.select_for_update(of=('self',)).select_related('order', 'user').get(pk=pid, status='pending')
                if _approve(p, request.user):
                    approved += 1
        except Payment.DoesNotExist:
            continue
    audit(request.user, 'payment.bulk_approve', f'{approved} payments', f'ids {ids[:30]}')
    return Response({'detail': f'{approved} payment(s) approved successfully.', 'approved': approved})


@api_view(['POST'])
@permission_classes([IsAdminRole])
def admin_expire_pending(request):
    cutoff = timezone.now() - timedelta(minutes=expiry_minutes())
    count = 0
    for p in Payment.objects.filter(status='pending', created_at__lte=cutoff):
        if p.mark_as_expired():
            count += 1
    audit(request.user, 'payment.expire_pending', f'{count} payments', '')
    return Response({'detail': f'{count} pending payment(s) expired.', 'expired': count})


@api_view(['GET'])
@permission_classes([IsAdminRole])
def admin_payment_stats(request):
    days = as_int(request.query_params.get('days'), 7, minimum=1, maximum=90)
    today = timezone.localdate()
    tz = timezone.get_current_timezone()
    out = []
    for i in range(days):
        day = today - timedelta(days=i)
        start = timezone.make_aware(timezone.datetime.combine(day, timezone.datetime.min.time()), tz)
        stats = Payment.objects.filter(created_at__gte=start, created_at__lt=start + timedelta(days=1)).aggregate(
            total=Count('id'), approved=Count('id', filter=Q(status='approved')),
            rejected=Count('id', filter=Q(status='rejected')), amount=Sum('amount', filter=Q(status='approved')))
        out.append({'date': day.isoformat(), 'total': stats['total'], 'approved': stats['approved'],
                    'rejected': stats['rejected'], 'amount': money(stats['amount'])})
    return Response({'daily_stats': list(reversed(out)), 'success_rate': round(Payment.get_success_rate(days), 1)})

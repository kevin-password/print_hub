"""Client-facing order endpoints."""
import base64
import logging
import os
from decimal import Decimal

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import FileResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from notifications.models import Notification
from orders.models import DeliveryZone, Order
from stations.models import Station
from .models import LoyaltyRedemption
from .permissions import is_admin, is_staff_member
from .services import (LOYALTY_REWARD_CAP, available_referral_bonus, loyalty_status, build_quote, lookup_discount, normalize_options, public_quote,
                       split_total)
from .throttles import UploadThrottle
from .utils import (PAID_STATUSES, as_bool, as_decimal, as_int, can_view_order, clean_text, detect_page_count,
                    paginated, serialize_order, validate_upload_file)

logger = logging.getLogger(__name__)

ORDER_RELATED = ('station', 'delivery_zone', 'client')


def _decode_data_url(data, default_name):
    """'data:image/png;base64,....' -> ContentFile or None."""
    try:
        header, payload = data.split(';base64,')
        ext = header.split('/')[-1].split('+')[0] or 'png'
        if ext == 'jpeg':
            ext = 'jpg'
        return ContentFile(base64.b64decode(payload), name=f'{default_name}.{ext}')
    except Exception:
        return None


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def orders_collection(request):
    if request.method == 'GET':
        qs = Order.objects.filter(client=request.user).select_related(*ORDER_RELATED).order_by('-created_at')
        st = (request.query_params.get('status') or '').strip()
        if st and st in dict(Order.STATUS_CHOICES):
            qs = qs.filter(status=st)
        search = (request.query_params.get('search') or '').strip()[:100]
        if search:
            qs = qs.filter(Q(file_name__icontains=search) | Q(id=int(search) if search.isdigit() else -1))
        return paginated(request, qs, lambda o: serialize_order(o, request.user))
    return _create_orders(request)


def _create_orders(request):
    throttle = UploadThrottle()
    if not throttle.allow_request(request, None):
        return Response({'detail': 'Too many uploads. Please try again later.'}, status=status.HTTP_429_TOO_MANY_REQUESTS)

    d = request.data
    user = request.user
    files = list(request.FILES.getlist('files')) or list(request.FILES.getlist('file'))
    passport_data = d.get('passport_data') or ''
    scanner_data = d.get('scanner_data') or ''
    order_type = d.get('order_type', 'document')

    # Camera / scanner captures are only used when no regular file was chosen.
    if not files:
        if passport_data:
            order_type = 'passport'
            cf = _decode_data_url(passport_data, 'passport_photo')
            files = [cf] if cf else []
        elif scanner_data:
            order_type = 'scanned'
            cf = _decode_data_url(scanner_data, 'scanned_document')
            files = [cf] if cf else []
        if (passport_data or scanner_data) and not files:
            return Response({'detail': 'Error processing captured image.'}, status=400)
    if not files:
        return Response({'detail': 'Please select at least one file.'}, status=400)
    if len(files) > 20:
        return Response({'detail': 'You can upload at most 20 files at a time.'}, status=400)

    for f in files:
        problem = validate_upload_file(f)
        if problem:
            return Response({'detail': f'Error in {f.name}: {problem}'}, status=400)

    station = None
    sid = as_int(d.get('station'))
    if sid:
        station = Station.objects.filter(pk=sid).first()

    opts = normalize_options(
        order_type=order_type,
        page_count=as_int(d.get('page_count'), 1),
        copies=as_int(d.get('copies'), 1, minimum=1, maximum=1000),
        is_color=as_bool(d.get('is_color')),
        is_double_sided=as_bool(d.get('is_double_sided')),
        binding=d.get('binding', 'none'),
        paper_size=d.get('paper_size', 'A4'),
        delivery_type=d.get('delivery_type', 'pickup'),
        delivery_zone_id=as_int(d.get('delivery_zone')),
        file_count=len(files),
    )
    if opts.delivery_type == 'delivery' and not opts.delivery_zone:
        return Response({'detail': 'Please choose a delivery zone.', 'field': 'delivery_zone'}, status=400)

    discount_code = clean_text(d.get('discount_code'), 50)
    q = build_quote(opts, discount_code, user=user)
    if discount_code and q['code_error']:
        return Response({'detail': q['code_error'], 'field': 'discount_code'}, status=400)

    notes = clean_text(d.get('notes'), 1000)
    extra = (f"Order Type: {dict(Order.ORDER_TYPE_CHOICES)[opts.order_type]}\n"
             f"Paper Size: {dict(Order.PAPER_SIZE_CHOICES)[opts.paper_size]}\nCopies: {opts.copies}")
    notes = f'{notes}\n{extra}' if notes else extra

    created = []
    try:
        with transaction.atomic():
            final_total = q['_total']
            referral_total = Decimal('0')
            if as_bool(d.get('use_referral_bonus')):
                from referrals.utils import apply_referral_discount
                referral_total, _ = apply_referral_discount(q['_after_code'] - Decimal('1'), user)
                final_total = max(q['_after_code'] - referral_total, Decimal('1'))

            loyalty_amount = Decimal('0')
            if as_bool(d.get('use_loyalty_reward')) and loyalty_status(user)['available'] > 0:
                loyalty_amount = min(Decimal(str(LOYALTY_REWARD_CAP)), final_total - Decimal('1'))
                loyalty_amount = max(loyalty_amount, Decimal('0'))
                final_total = final_total - loyalty_amount

            prices = split_total(final_total, q['_lines'])
            for idx, f in enumerate(files):
                order = Order(
                    client=user,
                    station=station,
                    file=f,
                    file_name=getattr(f, 'name', f'file_{idx + 1}')[:255],
                    page_count=q['pages_per_file'],
                    is_color=opts.is_color,
                    is_double_sided=opts.is_double_sided,
                    binding=opts.binding,
                    delivery_type=opts.delivery_type,
                    delivery_zone=opts.delivery_zone,
                    notes=f'{notes}\n(File {idx + 1} of {len(files)})' if len(files) > 1 else notes,
                    status='pending',
                    order_type=opts.order_type,
                    paper_size=opts.paper_size,
                    copies=opts.copies,
                    total_price=prices[idx],
                    referral_discount_applied=(referral_total / len(files)).quantize(Decimal('0.01')),
                )
                order.save()
                created.append(order)
            if q['_code_obj'] is not None:
                q['_code_obj'].use()
            if loyalty_amount > 0 and created:
                LoyaltyRedemption.objects.create(user=user, order=created[0], amount=loyalty_amount)
    except Exception as exc:
        logger.error('Error creating order: %s', exc, exc_info=True)
        return Response({'detail': 'Error creating order. Please try again.'}, status=500)

    try:
        from orders.views.helpers import send_order_confirmation_email
        for order in created:
            try:
                send_order_confirmation_email(order)
            except Exception as exc:
                logger.error('Confirmation email failed for order #%s: %s', order.id, exc)
    except Exception:
        pass

    body = {
        'orders': [serialize_order(o, user) for o in created],
        'count': len(created),
        'total': float(sum((o.total_price for o in created), Decimal('0'))),
    }
    return Response(body, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def dashboard(request):
    user = request.user
    mine = Order.objects.filter(client=user)
    stats = mine.aggregate(
        total_orders=Count('id'),
        completed_orders=Count('id', filter=Q(status='collected')),
        pending_orders=Count('id', filter=Q(status='pending')),
        active_orders=Count('id', filter=Q(status__in=['paid', 'printing', 'in_transit', 'ready'])),
        total_spent=Sum('total_price', filter=Q(status__in=PAID_STATUSES)),
    )
    stats['total_spent'] = float(stats['total_spent'] or 0)
    recent = mine.select_related(*ORDER_RELATED).order_by('-created_at')[:6]
    awaiting_payment = mine.filter(status='pending').exclude(payments__status='pending').select_related(*ORDER_RELATED)[:5]
    return Response({
        'stats': stats,
        'recent_orders': [serialize_order(o, user) for o in recent],
        'awaiting_payment': [serialize_order(o, user) for o in awaiting_payment],
        'unread_notifications': Notification.get_unread_count(user),
        'referral_balance': float(available_referral_bonus(user)),
        'loyalty': loyalty_status(user),
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def order_detail(request, order_id):
    try:
        order = Order.objects.select_related(*ORDER_RELATED).get(pk=order_id)
    except Order.DoesNotExist:
        return Response({'detail': 'Order not found.'}, status=404)
    if not can_view_order(request.user, order):
        return Response({'detail': 'You do not have permission to view this order.'}, status=403)
    return Response(serialize_order(order, request.user, detail=True))


def clone_order_for(request, src, note):
    """Create a new pending order for request.user from an existing order's file and settings."""
    if not src.file:
        return Response({'detail': 'The original file is no longer available. Please upload it again.'}, status=400)
    try:
        src.file.open('rb')
        try:
            content = ContentFile(src.file.read(), name=os.path.basename(src.file.name))
        finally:
            src.file.close()
    except Exception as exc:
        logger.warning('Reorder: could not read file of order #%s: %s', src.id, exc)
        return Response({'detail': 'The original file is no longer available. Please upload it again.'}, status=400)

    d = request.data
    zone = src.delivery_zone if (src.delivery_zone and src.delivery_zone.is_active) else None
    delivery_type = src.delivery_type if (src.delivery_type != 'delivery' or zone) else 'pickup'
    station = src.station
    sid = as_int(d.get('station'))
    if sid:
        station = Station.objects.filter(pk=sid).first() or station
    opts = normalize_options(
        order_type=src.order_type, page_count=src.page_count,
        copies=as_int(d.get('copies'), src.copies, minimum=1, maximum=1000),
        is_color=src.is_color, is_double_sided=src.is_double_sided, binding=src.binding,
        paper_size=src.paper_size, delivery_type=delivery_type,
        delivery_zone_id=zone.id if zone else None, file_count=1,
    )
    q = build_quote(opts, '', user=request.user)
    notes = f'{note}\nOrder Type: {dict(Order.ORDER_TYPE_CHOICES)[opts.order_type]}\n' \
            f'Paper Size: {dict(Order.PAPER_SIZE_CHOICES)[opts.paper_size]}\nCopies: {opts.copies}'
    try:
        with transaction.atomic():
            order = Order(
                client=request.user, station=station, file=content, file_name=src.file_name,
                page_count=q['pages_per_file'], is_color=opts.is_color, is_double_sided=opts.is_double_sided,
                binding=opts.binding, delivery_type=opts.delivery_type, delivery_zone=opts.delivery_zone,
                notes=notes, status='pending', order_type=opts.order_type, paper_size=opts.paper_size,
                copies=opts.copies, total_price=q['_total'],
            )
            order.save()
    except Exception as exc:
        logger.error('Error creating reorder: %s', exc, exc_info=True)
        return Response({'detail': 'Error creating order. Please try again.'}, status=500)
    return Response({'order': serialize_order(order, request.user), 'detail': f'Order #{order.id} created. Pay to start printing.'},
                    status=status.HTTP_201_CREATED)




@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([JSONParser, FormParser, MultiPartParser])
def order_reorder(request, order_id):
    """Print an earlier order again: same file and options, fresh price, new pending order."""
    throttle = UploadThrottle()
    if not throttle.allow_request(request, None):
        return Response({'detail': 'Too many uploads. Please try again later.'}, status=status.HTTP_429_TOO_MANY_REQUESTS)
    src = Order.objects.select_related('station', 'delivery_zone').filter(pk=order_id, client=request.user).first()
    if not src:
        return Response({'detail': 'Order not found.'}, status=404)
    return clone_order_for(request, src, f'Reorder of order #{src.id}')


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def order_cancel(request, order_id):
    with transaction.atomic():
        try:
            order = Order.objects.select_for_update(of=('self',)).select_related('client', 'station').get(pk=order_id)
        except Order.DoesNotExist:
            return Response({'detail': 'Order not found.'}, status=404)
        if order.client_id != request.user.id:
            return Response({'detail': 'You can only cancel your own orders.'}, status=403)
        if order.status not in ('pending', 'paid'):
            return Response({'detail': 'This order cannot be cancelled.'}, status=400)
        reason = clean_text(request.data.get('cancellation_reason') or request.data.get('reason'), 500)
        order.status = 'cancelled'
        order.cancellation_reason = reason or 'Cancelled by customer'
        order.cancelled_at = timezone.now()
        order.save(update_fields=['status', 'cancellation_reason', 'cancelled_at'])
        # a payment still waiting for approval would otherwise be approvable for a dead order
        for p in order.payments.filter(status='pending'):
            p.reject(reason='Order cancelled by customer')
    try:
        from orders.views.helpers import send_cancellation_email
        send_cancellation_email(order, order.cancellation_reason)
    except Exception as exc:
        logger.warning('Cancellation email failed: %s', exc)
    return Response(serialize_order(order, request.user, detail=True))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def order_download(request, order_id):
    """Owner or staff. Cloudinary files return a URL (the SPA opens it); local files stream."""
    try:
        order = Order.objects.get(pk=order_id)
    except Order.DoesNotExist:
        return Response({'detail': 'Order not found.'}, status=404)
    if order.client_id != request.user.id and not is_staff_member(request.user):
        logger.warning('Unauthorized download attempt by %s on order #%s', request.user, order.id)
        return Response({'detail': 'You do not have permission to download this file.'}, status=403)
    if not order.file:
        return Response({'detail': 'No file is attached to this order.'}, status=404)
    try:
        url = order.file.url
    except Exception as exc:
        logger.error('Storage error for order #%s: %s', order.id, exc)
        return Response({'detail': 'This file is temporarily unavailable.'}, status=503)
    if 'cloudinary.com' in url:
        if '/image/upload/' in url or '/video/upload/' in url:
            url = url.replace('/upload/', '/upload/fl_attachment/', 1)
        return Response({'url': url})
    try:
        fh = order.file.open('rb')
    except Exception as exc:
        logger.error('Could not open file for order #%s: %s', order.id, exc)
        return Response({'detail': 'This file is temporarily unavailable.'}, status=503)
    return FileResponse(fh, as_attachment=True, filename=os.path.basename(order.file.name or f'order_{order.id}'))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def analyze_file(request):
    """Detect page count and validate a file before the order is placed."""
    f = request.FILES.get('file')
    if not f:
        return Response({'detail': 'No file provided.'}, status=400)
    problem = validate_upload_file(f)
    if problem:
        return Response({'valid': False, 'detail': problem, 'file_name': f.name}, status=400)
    pages, method = detect_page_count(f)
    from .filecheck import file_warnings
    return Response({'valid': True, 'file_name': f.name, 'size': f.size, 'pages': pages, 'method': method,
                     'warnings': file_warnings(f, pages)})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def validate_discount(request):
    """Check a code against an order total (database codes first, then the three legacy codes)."""
    total = as_decimal(request.data.get('order_total'), None)
    if total is None or total < 0:
        return Response({'valid': False, 'error': 'Invalid order total'}, status=400)
    kind, ref, new_total, error = lookup_discount(request.data.get('code'), total)
    if error or kind is None:
        return Response({'valid': False, 'error': error or 'Invalid or expired discount code'})
    body = {
        'valid': True,
        'original_total': float(total),
        'discounted_total': float(new_total),
        'savings': float(total - new_total),
    }
    if kind == 'db':
        body.update({'discount_type': ref.get_discount_type_display(), 'discount_value': float(ref.discount_value),
                     'description': ref.description})
    else:
        body.update({'rate': f"{int(float(total - new_total) / float(total) * 100) if total else 0}%"})
    return Response(body)


# ---- capture tools (pass-through, as in the original; real image work happens in the browser) ----

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def analyze_passport(request):
    return Response({'success': True, 'analysis': {
        'face_position': {'status': 'pass', 'label': 'Centered'},
        'brightness': {'status': 'pass', 'label': 'Good'},
        'expression': {'status': 'pass', 'label': 'Neutral'},
        'eyes': {'status': 'pass', 'label': 'Visible'},
        'background': {'status': 'pass', 'label': 'Uniform'},
        'overall': {'status': 'pass', 'label': 'Good to capture!'},
    }})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def process_passport(request):
    return Response({'success': True, 'processed_image': request.data.get('image', '')})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def process_scan(request):
    return Response({'success': True, 'processed_image': request.data.get('image', '')})

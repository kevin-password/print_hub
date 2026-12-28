"""Agent / administrator endpoints for working orders and running the system."""
import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response

from notifications.models import Notification
from orders.models import Announcement, DeliveryZone, Order, SystemSettings
from orders.utils import apply_order_status_change, send_delayed_order_email
from stations.models import Station
from .audit import audit
from .pagination import StandardPagination
from .throttles import PickupVerifyThrottle
from .permissions import IsAdminRole, IsStaffMember, is_admin, is_agent
from .utils import (ACTIVE_STATUSES, as_bool, as_int, clean_text, filter_orders, order_summary_counts,
                    pickup_matches, serialize_order, serialize_station, serialize_user, serialize_zone)

User = get_user_model()
logger = logging.getLogger(__name__)

ORDER_RELATED = ('client', 'station', 'delivery_zone')
BULK_STATUSES = ['printing', 'in_transit', 'ready', 'collected', 'cancelled']
ANNOUNCEMENT_COLORS = ['bg-blue-600', 'bg-red-600', 'bg-green-600', 'bg-yellow-600', 'bg-purple-600']


def _bad(msg, code=400, **extra):
    return Response({'detail': msg, **extra}, status=code)


def _staff_queryset(user):
    qs = Order.objects.select_related(*ORDER_RELATED).order_by('-created_at')
    if is_admin(user):
        return qs
    if user.station_id:
        return qs.filter(station_id=user.station_id)
    return qs.none()


# ------------------------------------------------------------------ orders


@api_view(['GET'])
@permission_classes([IsStaffMember])
def staff_orders(request):
    user = request.user
    base = _staff_queryset(user)
    qs = filter_orders(base, request.query_params)

    if is_admin(user):
        summary = order_summary_counts()
    else:
        counts = base.aggregate(
            total=Count('id'),
            pending=Count('id', filter=Q(status='pending')),
            paid=Count('id', filter=Q(status='paid')),
            printing=Count('id', filter=Q(status='printing')),
            in_transit=Count('id', filter=Q(status='in_transit')),
            ready=Count('id', filter=Q(status='ready')),
            cancelled=Count('id', filter=Q(status='cancelled')),
        )
        today = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
        counts['collected_today'] = base.filter(status='collected', collected_at__gte=today).count()
        summary = counts
    active = base.filter(status__in=ACTIVE_STATUSES)
    summary['overdue'] = sum(1 for o in active if o.is_overdue)

    paginator = StandardPagination()
    page = paginator.paginate_queryset(qs, request)
    resp = paginator.get_paginated_response([serialize_order(o, user) for o in page])
    resp.data['summary'] = summary
    resp.data['unassigned_station'] = (is_agent(user) and not user.station_id)

    if is_agent(user):
        try:
            from finances.models import AgentEarning
            e = AgentEarning.objects.filter(agent=user).aggregate(
                total_earned=Sum('commission_amount'),
                pending=Sum('commission_amount', filter=Q(is_paid=False)),
                paid=Sum('commission_amount', filter=Q(is_paid=True)),
                total_orders=Count('id'))
            resp.data['earnings'] = {k: float(v or 0) for k, v in e.items()}
        except Exception as exc:
            logger.error('Error fetching agent earnings: %s', exc)
    return resp


@api_view(['POST'])
@permission_classes([IsStaffMember])
def staff_order_action(request, order_id):
    """update_status | notify_delay | cancel_order | postpone_order | add_note"""
    action = request.data.get('action')
    user = request.user
    try:
        with transaction.atomic():
            try:
                order = Order.objects.select_for_update(of=('self',)).select_related('client', 'station').get(pk=order_id)
            except Order.DoesNotExist:
                return _bad('Order not found.', 404)

            if is_agent(user) and (not user.station_id or order.station_id != user.station_id):
                return _bad('You can only update orders for your station.', 403)

            if action == 'update_status':
                new_status = request.data.get('status')
                if new_status not in dict(Order.STATUS_CHOICES):
                    return _bad('Invalid status.')
                if apply_order_status_change(order, new_status, user):
                    msg = f'Order #{order.id} updated to {order.get_status_display()}.'
                else:
                    msg = f'Order #{order.id} status unchanged.'
            elif action == 'notify_delay':
                reason = clean_text(request.data.get('delay_reason') or request.data.get('reason'), 300)
                if not reason:
                    return _bad('Please provide a delay reason.')
                Notification.create_notification(
                    user=order.client, notification_type='order_delayed', title='Order Delayed',
                    message=f'Your Order #{order.id} ({order.file_name}) has been delayed. Reason: {reason}',
                    link=f'/orders/{order.id}')
                try:
                    send_delayed_order_email(order, reason)
                except Exception as exc:
                    logger.warning('Delay email failed: %s', exc)
                msg = f'Delay notification sent for Order #{order.id}.'
            elif action == 'cancel_order':
                if order.status in ('collected', 'cancelled'):
                    return _bad('Cannot cancel this order.')
                order.status = 'cancelled'
                order.cancellation_reason = clean_text(request.data.get('cancellation_reason') or request.data.get('reason'), 500)
                order.cancelled_at = timezone.now()
                try:
                    with transaction.atomic():
                        order.save(update_fields=['status', 'cancellation_reason', 'cancelled_at'])
                except Exception as exc:                  # e.g. an old order whose price cannot be recalculated
                    logger.warning('Cancel via save() failed for order %s: %s', order.id, exc)
                    Order.objects.filter(pk=order.pk).update(status='cancelled', cancellation_reason=order.cancellation_reason,
                                                             cancelled_at=order.cancelled_at)
                msg = f'Order #{order.id} has been CANCELLED.'
            elif action == 'postpone_order':
                if order.status in ('collected', 'cancelled'):
                    return _bad('Cannot postpone this order.')
                minutes = as_int(request.data.get('extra_minutes'), 30)
                if not minutes or not (0 < minutes <= 1440):
                    return _bad('Please enter a valid number of minutes (1-1440).')
                Order.objects.filter(pk=order.pk).update(postponed_minutes=(order.postponed_minutes or 0) + minutes)
                msg = f'Order #{order.id} postponed by {minutes} minutes.'
            elif action == 'add_note':
                note = clean_text(request.data.get('note'), 500)
                if not note:
                    return _bad('Note cannot be empty.')
                stamp = timezone.localtime().strftime('%Y-%m-%d %H:%M')
                order.notes = f"{order.notes or ''}\n[{stamp}] {user.username}: {note}".strip()
                order.save(update_fields=['notes'])
                msg = f'Note added to Order #{order.id}.'
            else:
                return _bad('Unknown action.')
    except Exception as exc:
        logger.error('Staff action failed: %s', exc, exc_info=True)
        why = f' ({exc.__class__.__name__}: {str(exc)[:160]})' if is_admin(user) else ''
        return _bad('An error occurred. Please try again.' + why, 500)

    order.refresh_from_db()
    audit(user, f'order.{action}', f'order #{order.id}', msg)
    return Response({'detail': msg, 'order': serialize_order(order, user, detail=True)})


@api_view(['POST'])
@permission_classes([IsStaffMember])
@throttle_classes([PickupVerifyThrottle])
def verify_pickup(request):
    """Check a client's pickup code (typed, or read from the QR 'PH1:<order>:<code>') and optionally hand over."""
    raw = str(request.data.get('qr') or '').strip()
    order_id, code = as_int(request.data.get('order_id')), str(request.data.get('code') or '').strip()
    if raw:
        parts = raw.split(':')
        if len(parts) != 3 or parts[0] != 'PH1':
            return _bad('This is not a PrintHub pickup code.')
        order_id, code = as_int(parts[1]), parts[2]
    if not order_id or not code:
        return _bad('Enter the order number and the 6-character code.')
    user = request.user
    with transaction.atomic():
        try:
            order = Order.objects.select_for_update(of=('self',)).select_related('client', 'station', 'delivery_zone').get(pk=order_id)
        except Order.DoesNotExist:
            return _bad('Code does not match this order.', 404)
        if not pickup_matches(order, code):
            return _bad('Code does not match this order.', 404)
        if is_agent(user) and (not user.station_id or order.station_id != user.station_id):
            return _bad(f'This order belongs to {order.station.name if order.station else "another station"}.', 403)
        collected = False
        if order.status == 'ready' and as_bool(request.data.get('collect')):
            collected = bool(apply_order_status_change(order, 'collected', user))
            order.refresh_from_db()
        if order.status == 'ready':
            msg = 'Valid code. Ready to hand over.'
        elif collected or order.status == 'collected':
            msg = 'Handed over. Order marked as collected.' if collected else 'This order was already collected.'
        else:
            msg = f'Valid code, but the order is {order.get_status_display().lower()}, not ready yet.'
    if collected:
        audit(user, 'order.handover', f'order #{order.id}', 'pickup code verified')
    return Response({'detail': msg, 'valid': True, 'collected': collected, 'can_collect': order.status == 'ready',
                     'order': serialize_order(order, user, detail=False)})


@api_view(['POST'])
@permission_classes([IsAdminRole])
def bulk_status(request):
    new_status = request.data.get('status')
    ids = [i for i in (as_int(x) for x in (request.data.get('order_ids') or [])) if i]
    if new_status not in BULK_STATUSES:
        return _bad('Invalid status for bulk update.')
    if not ids:
        return _bad('No orders selected.')
    updated = 0
    for oid in ids:
        try:
            with transaction.atomic():
                order = Order.objects.select_for_update().get(pk=oid)
                if apply_order_status_change(order, new_status, request.user):
                    updated += 1
        except Order.DoesNotExist:
            continue
        except Exception as exc:
            logger.error('Bulk update failed for order %s: %s', oid, exc)
    audit(request.user, 'order.bulk_status', f'{updated} orders', f'to {new_status}: ids {ids[:30]}')
    return Response({'detail': f'Updated {updated} order(s) to {new_status}.', 'updated': updated})


# ------------------------------------------------------------------ system


@api_view(['GET', 'POST'])
@permission_classes([IsAdminRole])
def system_pause(request):
    s = SystemSettings.load()
    if request.method == 'POST':
        action = request.data.get('action')
        if action == 'pause' and not s.is_paused:
            s.is_paused = True
            s.pause_reason = clean_text(request.data.get('reason') or 'Unforeseen circumstances', 200)
            s.pause_started_at = timezone.now()
            s.save()
        elif action == 'resume' and s.is_paused:
            if s.pause_started_at:
                s.total_paused_seconds += (timezone.now() - s.pause_started_at).total_seconds()
            s.is_paused = False
            s.pause_started_at = None
            s.save()
        elif action not in ('pause', 'resume'):
            return _bad('Unknown action.')
    if request.method == 'POST':
        audit(request.user, f"system.{request.data.get('action')}", 'order intake', s.pause_reason)
    return Response({
        'is_paused': s.is_paused, 'pause_reason': s.pause_reason,
        'paused_since': s.pause_started_at, 'total_paused_seconds': s.get_current_paused_seconds(),
    })


@api_view(['GET', 'POST'])
@permission_classes([IsAdminRole])
def announcement(request):
    ann = Announcement.get_active()
    if request.method == 'POST':
        if as_bool(request.data.get('delete')):
            Announcement.objects.filter(is_active=True).update(is_active=False)
            return Response({'detail': 'Announcement removed.', 'announcement': None})
        message = clean_text(request.data.get('message'), 2000)
        if not message:
            return _bad('Message cannot be empty.')
        color = request.data.get('color', 'bg-blue-600')
        if color not in ANNOUNCEMENT_COLORS:
            color = 'bg-blue-600'
        ann = ann or Announcement()
        ann.title = clean_text(request.data.get('title') or 'Announcement', 200)
        ann.message = message
        ann.background_color = color
        ann.is_active = as_bool(request.data.get('is_active'), True)
        ann.show_on_home = as_bool(request.data.get('show_on_home'), True)
        ann.save()
    if request.method == 'POST':
        audit(request.user, 'announcement.save', 'announcement', (ann.message if ann else '')[:120])
    body = {'id': ann.id, 'title': ann.title, 'message': ann.message, 'color': ann.background_color,
            'is_active': ann.is_active, 'show_on_home': ann.show_on_home} if ann else None
    return Response({'announcement': body, 'colors': ANNOUNCEMENT_COLORS})


# ------------------------------------------------------------------ people / places


@api_view(['GET'])
@permission_classes([IsAdminRole])
def agents(request):
    qs = User.objects.filter(role='agent').select_related('station')
    return Response({
        'agents': [serialize_user(a) for a in qs],
        'stations': [serialize_station(s) for s in Station.objects.all()],
    })


@api_view(['POST'])
@permission_classes([IsAdminRole])
def assign_agent_station(request, agent_id):
    try:
        agent = User.objects.get(pk=agent_id, role='agent')
    except User.DoesNotExist:
        return _bad('Agent not found.', 404)
    sid = as_int(request.data.get('station'))
    if sid and not Station.objects.filter(pk=sid).exists():
        return _bad('Station not found.', 404)
    agent.station_id = sid or None
    agent.save(update_fields=['station'])
    audit(request.user, 'agent.station', f'agent {agent.username}', f'station id {sid}')
    return Response({'detail': f'Station updated for agent {agent.username}.', 'agent': serialize_user(agent)})


@api_view(['GET'])
@permission_classes([IsAdminRole])
def users(request):
    qs = User.objects.select_related('station').order_by('-date_joined')
    role = request.query_params.get('role')
    if role in ('client', 'agent', 'admin'):
        qs = qs.filter(role=role)
    search = (request.query_params.get('search') or '').strip()[:100]
    if search:
        qs = qs.filter(Q(username__icontains=search) | Q(email__icontains=search) | Q(phone_number__icontains=search))
    paginator = StandardPagination()
    page = paginator.paginate_queryset(qs, request)
    data = []
    for u in page:
        item = serialize_user(u)
        item['is_active'] = u.is_active
        data.append(item)
    return paginator.get_paginated_response(data)


@api_view(['PATCH'])
@permission_classes([IsAdminRole])
def user_update(request, user_id):
    try:
        u = User.objects.get(pk=user_id)
    except User.DoesNotExist:
        return _bad('User not found.', 404)
    if u.pk == request.user.pk and (request.data.get('role') not in (None, u.role) or request.data.get('is_active') is False):
        return _bad('You cannot change your own role or deactivate yourself.')
    fields = []
    role = request.data.get('role')
    if role is not None:
        if role not in ('client', 'agent', 'admin'):
            return _bad('Invalid role.')
        u.role = role
        fields.append('role')
    if 'is_active' in request.data:
        u.is_active = as_bool(request.data.get('is_active'))
        fields.append('is_active')
    if 'station' in request.data:
        sid = as_int(request.data.get('station'))
        u.station_id = sid or None
        fields.append('station')
    if fields:
        u.save(update_fields=fields)
    out = serialize_user(u)
    out['is_active'] = u.is_active
    audit(request.user, 'user.update', f'user {u.username}', ', '.join(f'{k}={request.data.get(k)}' for k in ('role', 'is_active', 'station') if k in request.data))
    return Response(out)


@api_view(['GET', 'POST'])
@permission_classes([IsAdminRole])
def stations_admin(request):
    if request.method == 'POST':
        name = clean_text(request.data.get('name'), 100)
        if not name:
            return _bad('Station name is required.')
        s = Station.objects.create(name=name, location_description=clean_text(request.data.get('location_description'), 500))
        return Response(serialize_station(s), status=201)
    return Response([serialize_station(s) for s in Station.objects.all()])


@api_view(['PATCH', 'DELETE'])
@permission_classes([IsAdminRole])
def station_detail(request, station_id):
    try:
        s = Station.objects.get(pk=station_id)
    except Station.DoesNotExist:
        return _bad('Station not found.', 404)
    if request.method == 'DELETE':
        s.delete()
        return Response(status=204)
    if 'name' in request.data:
        name = clean_text(request.data.get('name'), 100)
        if not name:
            return _bad('Station name is required.')
        s.name = name
    if 'location_description' in request.data:
        s.location_description = clean_text(request.data.get('location_description'), 500)
    s.save()
    return Response(serialize_station(s))


@api_view(['GET', 'POST'])
@permission_classes([IsAdminRole])
def zones_admin(request):
    if request.method == 'POST':
        name = clean_text(request.data.get('name'), 100)
        fee = as_int(request.data.get('delivery_fee'), 0, minimum=0)
        if not name:
            return _bad('Zone name is required.')
        z = DeliveryZone.objects.create(name=name, description=clean_text(request.data.get('description'), 255),
                                        delivery_fee=fee, is_active=as_bool(request.data.get('is_active'), True))
        return Response({**serialize_zone(z), 'is_active': z.is_active}, status=201)
    return Response([{**serialize_zone(z), 'is_active': z.is_active} for z in DeliveryZone.objects.all()])


@api_view(['PATCH', 'DELETE'])
@permission_classes([IsAdminRole])
def zone_detail(request, zone_id):
    try:
        z = DeliveryZone.objects.get(pk=zone_id)
    except DeliveryZone.DoesNotExist:
        return _bad('Zone not found.', 404)
    if request.method == 'DELETE':
        z.delete()
        return Response(status=204)
    if 'name' in request.data:
        z.name = clean_text(request.data.get('name'), 100) or z.name
    if 'description' in request.data:
        z.description = clean_text(request.data.get('description'), 255)
    if 'delivery_fee' in request.data:
        z.delivery_fee = as_int(request.data.get('delivery_fee'), z.delivery_fee, minimum=0)
    if 'is_active' in request.data:
        z.is_active = as_bool(request.data.get('is_active'))
    z.save()
    return Response({**serialize_zone(z), 'is_active': z.is_active})

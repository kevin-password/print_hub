"""Endpoints for paying with an MTN MoMo prompt."""
from datetime import timedelta

from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from orders.models import Order
from . import momo
from .models import MomoRequest
from .throttles import PaymentSubmitThrottle


def _bad(msg, code=400):
    return Response({'detail': msg}, status=code)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def config(request):
    return Response({'enabled': momo.configured(), 'sandbox': momo.sandbox() if momo.configured() else False})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def pay(request, order_id):
    if not momo.configured():
        return _bad('MTN prompt payments are not switched on yet. Please use the manual method.', 503)
    if not PaymentSubmitThrottle().allow_request(request, None):
        return _bad('Too many attempts. Please wait a few minutes.', 429)
    order = Order.objects.filter(pk=order_id, client=request.user).first()
    if not order:
        return _bad('Order not found.', 404)
    if order.status != 'pending':
        return _bad(f'This order is already {order.get_status_display().lower()}.', 409)
    recent = MomoRequest.objects.filter(order=order, status='pending', created_at__gte=timezone.now() - timedelta(minutes=3)).first()
    if recent:
        return Response({'ref': recent.ref, 'status': 'pending', 'detail': 'A prompt was already sent. Approve it on your phone.'})
    req, err = momo.start(order, request.user, request.data.get('phone') or request.user.phone_number)
    if err:
        return _bad(err, 400)
    return Response({'ref': req.ref, 'status': 'pending', 'detail': 'Check your phone and enter your MoMo PIN to approve.'}, status=201)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def status(request, ref):
    req = MomoRequest.objects.select_related('order').filter(ref=ref, user=request.user).first()
    if not req:
        return _bad('Not found.', 404)
    momo.check(req)
    req.order.refresh_from_db()
    detail = {'pending': 'Waiting for you to approve on your phone.', 'successful': 'Payment received. Your order is paid.',
              'failed': 'The payment was not completed' + (f' ({req.reason}).' if req.reason else '.')}[req.status]
    return Response({'status': req.status, 'detail': detail, 'order_status': req.order.status})

"""Problems seen in people's browsers, so they reach the admin instead of disappearing."""
import hashlib
import re

from django.db.models import F
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import ClientError
from .permissions import IsAdminRole
from .throttles import FlexibleRateThrottle
from .utils import clean_text, paginated


class ErrorReportThrottle(FlexibleRateThrottle):
    scope = 'client_errors'
    rate_string = '30/10m'


def _clean_page(url):
    """Keep the route, drop query strings and ids so one bug is one row."""
    path = re.sub(r'^https?://[^/]+', '', str(url or '')).split('?')[0].split('#')[0]
    return re.sub(r'/\d+', '/:id', path)[:200]


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([ErrorReportThrottle])
def report(request):
    d = request.data
    message = clean_text(d.get('message'), 300)
    if not message:
        return Response({'ok': False}, status=400)
    kind = d.get('kind') if d.get('kind') in ('crash', 'promise', 'api') else 'crash'
    page = _clean_page(d.get('page'))
    source = clean_text(d.get('source'), 200)
    fp = hashlib.sha1(f'{kind}|{message}|{page}|{source}'.encode()).hexdigest()[:40]
    user = request.user if request.user.is_authenticated else None
    row, created = ClientError.objects.get_or_create(fingerprint=fp, defaults={
        'kind': kind, 'message': message, 'stack': clean_text(d.get('stack'), 3000), 'page': page, 'source': source,
        'user': user, 'device': clean_text(d.get('device'), 200), 'build': clean_text(d.get('build'), 40)})
    if not created:
        ClientError.objects.filter(pk=row.pk).update(count=F('count') + 1, resolved=False, user=user or row.user_id,
                                                     build=clean_text(d.get('build'), 40) or row.build)
    return Response({'ok': True})


def _ser(e):
    return {'id': e.id, 'kind': e.kind, 'message': e.message, 'stack': e.stack, 'page': e.page, 'source': e.source,
            'user': e.user.username if e.user_id else '', 'device': e.device, 'build': e.build, 'count': e.count,
            'resolved': e.resolved, 'first_seen': e.first_seen, 'last_seen': e.last_seen}


@api_view(['GET'])
@permission_classes([IsAdminRole])
def listing(request):
    qs = ClientError.objects.select_related('user')
    if request.query_params.get('status') != 'all':
        qs = qs.filter(resolved=False)
    resp = paginated(request, qs, _ser)
    resp.data['open'] = ClientError.objects.filter(resolved=False).count()
    return resp


@api_view(['POST'])
@permission_classes([IsAdminRole])
def action(request, err_id):
    row = ClientError.objects.filter(pk=err_id).first()
    if not row:
        return Response({'detail': 'Not found.'}, status=404)
    if request.data.get('action') == 'delete':
        row.delete()
    else:
        row.resolved = request.data.get('action') != 'reopen'
        row.save(update_fields=['resolved'])
    return Response({'detail': 'Done.'})

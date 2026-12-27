"""Endpoints the native Android app needs on top of the website API."""
import os

from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .audit import audit
from .models import ExpoPushToken
from .utils import clean_text

User = get_user_model()


@api_view(['POST', 'DELETE'])
@permission_classes([IsAuthenticated])
def expo_token(request):
    token = clean_text(request.data.get('token'), 200)
    if not token.startswith(('ExponentPushToken[', 'ExpoPushToken[')):
        return Response({'detail': 'Not a valid push token.'}, status=400)
    if request.method == 'DELETE':
        ExpoPushToken.objects.filter(token=token, user=request.user).delete()
        return Response({'detail': 'Removed.'})
    ExpoPushToken.objects.update_or_create(token=token, defaults={'user': request.user, 'platform': clean_text(request.data.get('platform'), 12)})
    return Response({'detail': 'Saved.'})


@api_view(['GET'])
@permission_classes([AllowAny])
def app_version(request):
    """Lets the app tell people a newer version is available."""
    return Response({'latest': os.environ.get('APP_LATEST_VERSION', '1.0.0'), 'minimum': os.environ.get('APP_MIN_VERSION', '1.0.0'),
                     'url': os.environ.get('APP_DOWNLOAD_URL', 'https://www.printhubug.com')})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def delete_account(request):
    """Closes the account for good: sign-in is removed and personal details are erased.
    Orders and payments stay as anonymous financial records, which the privacy policy explains."""
    user = request.user
    if not user.check_password(request.data.get('password') or ''):
        return Response({'detail': 'That password is not correct.', 'field': 'password'}, status=400)
    if user.is_superuser or user.role in ('admin', 'agent'):
        return Response({'detail': 'Staff accounts must be closed by an administrator.'}, status=403)
    audit(user, 'account_deleted', f'user-{user.pk}')
    Token.objects.filter(user=user).delete()
    ExpoPushToken.objects.filter(user=user).delete()
    user.expo_tokens.all().delete()
    uid = user.pk
    user.username = f'deleted-{uid}'
    user.email = f'deleted-{uid}@deleted.invalid'
    user.first_name = user.last_name = ''
    user.phone_number = ''
    user.is_active = False
    user.set_unusable_password()
    user.save()
    return Response({'detail': 'Your account has been deleted.'})

"""Push notifications for the native app, sent through Expo's free push service."""
import json
import logging
import threading
import urllib.request

from django.db import transaction
from django.db.models.signals import post_save

logger = logging.getLogger(__name__)
URL = 'https://exp.host/--/api/v2/push/send'


def _send(user_id, title, body, link):
    from .models import ExpoPushToken
    tokens = list(ExpoPushToken.objects.filter(user_id=user_id).values_list('token', flat=True))
    if not tokens:
        return
    msgs = [{'to': t, 'title': title[:100], 'body': body[:240], 'sound': 'default', 'channelId': 'default',
             'data': {'link': link or ''}} for t in tokens]
    try:
        req = urllib.request.Request(URL, data=json.dumps(msgs).encode(), method='POST',
                                     headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
        with urllib.request.urlopen(req, timeout=10) as r:
            result = json.loads(r.read() or b'{}')
        for tok, res in zip(tokens, result.get('data', [])):    # forget phones that uninstalled the app
            if res.get('status') == 'error' and (res.get('details') or {}).get('error') == 'DeviceNotRegistered':
                ExpoPushToken.objects.filter(token=tok).delete()
    except Exception as exc:
        logger.warning('Expo push failed: %s', exc)


def _on_notification_saved(sender, instance, created, **kwargs):
    if not created:
        return
    transaction.on_commit(lambda: threading.Thread(
        target=_send, args=(instance.user_id, instance.title, instance.message, instance.link), daemon=True).start())


def connect():
    from notifications.models import Notification
    post_save.connect(_on_notification_saved, sender=Notification, dispatch_uid='api_expo_push_on_notification')

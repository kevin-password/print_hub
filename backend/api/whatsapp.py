"""WhatsApp order updates. Two ways to send:

1. Official: Meta WhatsApp Cloud API (WHATSAPP_API_TOKEN + WHATSAPP_PHONE_NUMBER_ID).
2. Free gateway: your own WhatsApp number linked to the small program in whatsapp-gateway/
   (WHATSAPP_GATEWAY_URL, optional WHATSAPP_GATEWAY_KEY). This is unofficial, see its README.
If both are set, the official API is used.

Official API notes. Business-started messages must use an approved
template: set WHATSAPP_TEMPLATE_NAME (one body variable, the message). Without a template a plain text
message is sent, which WhatsApp only delivers if the client wrote to your number in the last 24 hours.
"""
import logging
import os
import re
import threading
import time

import requests
from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_save

logger = logging.getLogger(__name__)
API = 'https://graph.facebook.com/v20.0/{pid}/messages'
SKIP_TYPES = {'commission_paid', 'payment_pending'}


def cloud_configured():
    return bool(getattr(settings, 'WHATSAPP_API_TOKEN', '') and getattr(settings, 'WHATSAPP_PHONE_NUMBER_ID', ''))


def gateway_configured():
    return bool(getattr(settings, 'WHATSAPP_GATEWAY_URL', ''))


def worker_key():
    return os.environ.get('WORKER_KEY', '')


def queue_configured():
    """The sender program (whatsapp-gateway) picks messages up over the internet, so it can run on your phone."""
    return bool(worker_key())


def configured():
    return cloud_configured() or gateway_configured() or queue_configured()


def worker_online():
    """True if the sender program asked for messages in the last few minutes."""
    from django.core.cache import cache
    return bool(cache.get('wa_worker_seen'))


def mark_worker_seen():
    from django.core.cache import cache
    cache.set('wa_worker_seen', time.time(), 180)


def normalize_phone(raw):
    """Ugandan numbers in any common format -> 2567XXXXXXXX. Returns '' if it does not look like a phone number."""
    digits = re.sub(r'\D', '', str(raw or ''))
    if digits.startswith('00'):
        digits = digits[2:]
    if digits.startswith('0') and len(digits) == 10:
        digits = '256' + digits[1:]
    elif len(digits) == 9:
        digits = '256' + digits
    return digits if 10 <= len(digits) <= 15 else ''


def send_whatsapp(phone, text):
    """Returns (ok, error_message)."""
    if not configured():
        return False, 'WhatsApp is not set up on this server yet.'
    to = normalize_phone(phone)
    if not to:
        return False, 'Add a valid phone number to your profile first.'
    if not cloud_configured():
        return _send_gateway(to, text) if gateway_configured() else _enqueue(to, text)
    template = getattr(settings, 'WHATSAPP_TEMPLATE_NAME', '')
    if template:
        body = {'messaging_product': 'whatsapp', 'to': to, 'type': 'template', 'template': {
            'name': template, 'language': {'code': getattr(settings, 'WHATSAPP_TEMPLATE_LANG', 'en')},
            'components': [{'type': 'body', 'parameters': [{'type': 'text', 'text': text[:900].replace('\n', ' ')}]}]}}
    else:
        body = {'messaging_product': 'whatsapp', 'to': to, 'type': 'text', 'text': {'body': text[:1500]}}
    try:
        r = requests.post(API.format(pid=settings.WHATSAPP_PHONE_NUMBER_ID), json=body, timeout=10,
                          headers={'Authorization': f'Bearer {settings.WHATSAPP_API_TOKEN}'})
    except requests.RequestException as exc:
        logger.warning('WhatsApp request failed: %s', exc)
        return False, 'Could not reach WhatsApp. Try again later.'
    if r.status_code >= 300:
        try:
            msg = r.json().get('error', {}).get('message', '')
        except ValueError:
            msg = ''
        logger.warning('WhatsApp rejected message (%s): %s', r.status_code, msg)
        return False, msg or 'WhatsApp did not accept the message.'
    return True, ''


def _enqueue(to, text):
    from .models import WhatsAppQueue
    WhatsAppQueue.objects.create(phone=to, text=text[:1500])
    return True, ''


def _send_gateway(to, text):
    headers = {'X-API-Key': getattr(settings, 'WHATSAPP_GATEWAY_KEY', '')}
    try:
        r = requests.post(settings.WHATSAPP_GATEWAY_URL.rstrip('/') + '/send', json={'to': to, 'text': text[:1500]},
                          headers=headers, timeout=15)
    except requests.RequestException as exc:
        logger.warning('WhatsApp gateway unreachable: %s', exc)
        return False, 'The WhatsApp gateway is not running or cannot be reached.'
    if r.status_code >= 300:
        try:
            msg = r.json().get('error', '')
        except ValueError:
            msg = ''
        return False, msg or 'The WhatsApp gateway did not accept the message.'
    return True, ''


def _deliver(user_id, text):
    from django.contrib.auth import get_user_model
    user = get_user_model().objects.filter(pk=user_id).only('phone_number').first()
    if user:
        send_whatsapp(user.phone_number, text)


def _on_notification_saved(sender, instance, created, **kwargs):
    if not created or not configured() or instance.notification_type in SKIP_TYPES:
        return
    from .models import WhatsAppOptIn
    if not WhatsAppOptIn.objects.filter(user_id=instance.user_id, enabled=True).exists():
        return
    from .models import TelegramLink
    if TelegramLink.objects.filter(user_id=instance.user_id, muted=False).exists():      # they get it on Telegram instead
        return
    text = f'PrintHub: {instance.title}. {instance.message}'
    transaction.on_commit(lambda: threading.Thread(target=_deliver, args=(instance.user_id, text), daemon=True).start())


def connect():
    from notifications.models import Notification
    post_save.connect(_on_notification_saved, sender=Notification, dispatch_uid='api_whatsapp_on_notification')

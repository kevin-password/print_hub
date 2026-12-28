"""Telegram bot: the webhook Telegram calls, plus the screens' endpoints for linking chats."""
import hmac

from django.contrib.auth import get_user_model
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from . import telegram as tg
from . import tg_bot, tg_client
from .models import TelegramChat, TelegramLink
from .permissions import IsAdminRole, IsStaffMember, is_admin, is_agent

User = get_user_model()


def _bad(msg, code=400):
    return Response({'detail': msg}, status=code)


# ---------------------------------------------------------------- endpoints for the website

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def status(request):
    link = TelegramLink.objects.filter(user=request.user).first()
    body = {'configured': tg.configured(), 'bot': tg.bot_username() if tg.configured() else '',
            'linked': bool(link), 'username': link.tg_username if link else '', 'is_admin': is_admin(request.user),
            'staff': is_admin(request.user) or is_agent(request.user), 'muted': bool(link and link.muted)}
    if is_admin(request.user):
        from stations.models import Station
        groups = {c.station_id: c for c in TelegramChat.objects.filter(kind='station')}
        body['stations'] = [{'id': s.id, 'name': s.name, 'group': groups[s.id].title or 'Linked group' if s.id in groups else '',
                             'chat_id': groups[s.id].id if s.id in groups else None} for s in Station.objects.all()]
        body['admin_groups'] = [{'id': c.id, 'title': c.title or 'Linked group'} for c in TelegramChat.objects.filter(kind='admin')]
    return Response(body)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def link_code(request):
    if not tg.configured():
        return _bad('Telegram is not set up on the server yet.', 409)
    code = tg.new_code('user', request.user.pk)
    return Response({'code': code, 'url': f'https://t.me/{tg.bot_username()}?start={code}'})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def unlink(request):
    TelegramLink.objects.filter(user=request.user).delete()
    return Response({'detail': 'Telegram alerts switched off for you.'})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def test_message(request):
    link = TelegramLink.objects.filter(user=request.user).first()
    if not link:
        return _bad('Link your Telegram first.', 409)
    r = tg.send(link.chat_id, '✅ PrintHub alerts are working. You will get new order and payment alerts here.')
    return Response({'detail': 'Test message sent.'}) if r.get('ok') else _bad('Telegram did not accept the message. Open the bot and press Start again.', 502)


@api_view(['POST'])
@permission_classes([IsAdminRole])
def chat_code(request):
    if not tg.configured():
        return _bad('Telegram is not set up on the server yet.', 409)
    kind = request.data.get('kind')
    if kind == 'station':
        from stations.models import Station
        s = Station.objects.filter(pk=request.data.get('station_id')).first()
        if not s:
            return _bad('Station not found.', 404)
        code = tg.new_code('station', s.pk)
    elif kind == 'admin':
        code = tg.new_code('admin')
    else:
        return _bad('Choose a station or the admin group.')
    return Response({'code': code, 'command': f'/link {code}', 'bot': tg.bot_username()})


@api_view(['POST'])
@permission_classes([IsAdminRole])
def chat_remove(request):
    TelegramChat.objects.filter(pk=request.data.get('id')).delete()
    return Response({'detail': 'Group unlinked.'})


@api_view(['POST'])
@permission_classes([IsAdminRole])
def setup(request):
    """Tells Telegram where to send button presses and commands. Safe to run again."""
    if not tg.configured():
        return _bad('Add TELEGRAM_BOT_TOKEN to the server settings first.', 409)
    base = request.build_absolute_uri('/').replace('http://', 'https://').rstrip('/')
    r = tg.call('setWebhook', {'url': f'{base}/api/v1/telegram/webhook/', 'secret_token': tg.webhook_secret(),
                               'allowed_updates': ['message', 'callback_query']})
    if not r.get('ok'):
        return _bad(f"Telegram said: {r.get('description', 'unknown error')}", 502)
    tg_bot.setup_commands()
    return Response({'detail': 'Connected. The bot can now answer commands and buttons.', 'bot': tg.bot_username()})


# ---------------------------------------------------------------- the webhook

@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def webhook(request):
    given = request.META.get('HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN', '')
    if not tg.configured() or not hmac.compare_digest(given, tg.webhook_secret()):
        return Response(status=401)
    u = request.data or {}
    try:
        if u.get('callback_query'):
            _callback(u['callback_query'])
        elif u.get('message'):
            _message(u['message'])
    except Exception as exc:                 # never let one bad update make Telegram retry forever
        tg.logger.warning('Telegram update failed: %s', exc, exc_info=True)
    return Response({'ok': True})


def _staff_for(tg_user_id):
    link = TelegramLink.objects.filter(tg_user_id=tg_user_id, user__is_active=True).select_related('user').first()
    return link.user if link else None


def _message(m):
    chat = m.get('chat') or {}
    chat_id = chat.get('id')
    sender = m.get('from') or {}
    text = (m.get('text') or '').strip()
    if chat_id is None:
        return
    private = chat.get('type') == 'private'
    if m.get('contact'):
        return tg_client.handle_contact(chat_id, sender, m['contact'], private)
    if m.get('document') or m.get('photo'):
        user = _staff_for(sender.get('id')) if private else None
        if not user:
            return join_or_ignore(chat_id, private)
        if tg_bot.is_staff(user):
            return tg.send(chat_id, 'Files are for clients ordering prints. To get a customer’s document, use /file 123 or the 📄 button on an order.')
        return tg_client.handle_file(chat_id, user, m)
    if not text:
        return
    if not text.startswith('/'):
        user = _staff_for(sender.get('id')) if private else None     # plain text: an order number or a search, in private chats only
        if not user:
            return join_or_ignore(chat_id, private)
        if tg_client.handle_text(chat_id, user, text):
            return
        res = tg_bot.free_text(user, text) if tg_bot.is_staff(user) else tg_client.cmd_menu(user)
        return tg.send(chat_id, *res) if res else None
    parts = text.split()
    cmd = parts[0].split('@')[0].lower()
    arg = parts[1] if len(parts) > 1 else ''
    full_arg = text.split(None, 1)[1].strip() if len(parts) > 1 else ''

    if cmd == '/start' and arg:
        row = tg.use_code(arg, 'user')
        user = User.objects.filter(pk=row.ref_id, is_active=True).first() if row else None
        if not user or not private:
            return tg.send(chat_id, 'That link code is not valid or has expired. Make a new one in PrintHub.')
        TelegramLink.objects.update_or_create(user=user, defaults={'chat_id': chat_id, 'tg_user_id': sender.get('id') or 0, 'tg_username': sender.get('username', '')})
        if tg_bot.is_staff(user):
            return tg.send(chat_id, f'✅ Linked to <b>{user.username}</b>. New order and payment alerts will arrive here.\nSend /menu to see what I can do.')
        tg.send(chat_id, f'✅ You are connected, <b>{user.username}</b>! Your order updates will arrive here.')
        return tg.send(chat_id, *tg_client.cmd_menu(user))
    if cmd == '/start':
        user = _staff_for(sender.get('id'))
        if user:
            return tg.send(chat_id, *(tg_bot.cmd_menu(user) if tg_bot.is_staff(user) else tg_client.cmd_menu(user)))
        return join_or_ignore(chat_id, private)
    if cmd == '/link':
        user = _staff_for(sender.get('id'))
        if not user or not is_admin(user):
            return tg.send(chat_id, 'Only a linked PrintHub admin can link a group.')
        row = tg.use_code(arg, 'station') or tg.use_code(arg, 'admin')
        if not row:
            return tg.send(chat_id, 'That code is not valid or has expired. Make a new one in PrintHub.')
        if row.kind == 'station':
            TelegramChat.objects.update_or_create(chat_id=chat_id, defaults={'kind': 'station', 'station_id': row.ref_id, 'title': chat.get('title', '')})
        else:
            TelegramChat.objects.update_or_create(chat_id=chat_id, defaults={'kind': 'admin', 'station': None, 'title': chat.get('title', '')})
        return tg.send(chat_id, '✅ This group is linked and will receive PrintHub alerts.')
    if cmd == '/whoami':
        user = _staff_for(sender.get('id'))
        return tg.send(chat_id, f'You are <b>{user.username}</b> on PrintHub.' if user else 'Your Telegram is not linked to PrintHub yet.')
    user = _staff_for(sender.get('id'))
    if cmd == '/help' and not user:
        return tg.send(chat_id, '/whoami shows who you are on PrintHub.\n/link CODE links this group (admins only).')
    if user and not tg_bot.is_staff(user):
        res = tg_client.run(user, cmd[1:], full_arg)
        return tg.send(chat_id, *res) if res else None
    if cmd[1:] in tg_bot.COMMANDS or cmd == '/file':
        if not user:
            return tg.send(chat_id, 'Link your PrintHub account first: Profile, then Link Telegram.')
        res = tg_bot.run(user, cmd[1:], full_arg)
        if res and res[0] is None:                         # /file 123: send the document itself
            note = tg_bot.send_order_file(user, int(res[1]), chat_id)
            return tg.send(chat_id, note) if note else None
        if res:
            return tg.send(chat_id, *res)


def join_or_ignore(chat_id, private):
    return tg_client.join_prompt(chat_id) if private else None


def _callback(cb):
    cid = cb.get('id')
    msg = cb.get('message') or {}
    chat_id = (msg.get('chat') or {}).get('id')
    user = _staff_for((cb.get('from') or {}).get('id'))
    answer = lambda text, alert=True: tg.call('answerCallbackQuery', {'callback_query_id': cid, 'text': text, 'show_alert': alert})
    if not user:
        return answer('Link your PrintHub account first (Profile > Link Telegram).')
    try:
        kind, action, obj = (cb.get('data') or '').split(':')
        obj = int(obj)
    except ValueError:
        return answer('That button is not valid.')

    note = None
    if kind == 'o':
        from orders.models import Order
        from orders.utils import apply_order_status_change
        o = Order.objects.select_related('station', 'client').filter(pk=obj).first()
        if not o or action not in ('printing', 'ready', 'collected'):
            return answer('Order not found.')
        if is_agent(user) and (not user.station_id or o.station_id != user.station_id):
            return answer('This order belongs to another station.')
        if not (is_admin(user) or is_agent(user)):
            return answer('Only staff can do this.')
        changed = apply_order_status_change(o, action, user)
        note = f'Order #{o.id}: {o.get_status_display()}' if changed else f'Order #{o.id} is already {o.get_status_display()}'
        nxt = {'printing': ('✅ Mark ready', f'o:ready:{o.id}'), 'ready': None}.get(action)
        if chat_id and msg.get('message_id'):
            tg.call('editMessageReplyMarkup', {'chat_id': chat_id, 'message_id': msg['message_id'],
                                               'reply_markup': {'inline_keyboard': [[{'text': nxt[0], 'callback_data': nxt[1]}]] if nxt else []}})
    elif kind == 'p':
        if not is_admin(user):
            return answer('Only admins can approve payments.')
        from django.db import transaction
        from notifications.models import Notification
        from payments.models import Payment
        from .views_payments import _approve
        with transaction.atomic():
            p = Payment.objects.select_for_update(of=('self',)).select_related('order', 'user').filter(pk=obj).first()
            if not p:
                return answer('Payment not found.')
            if action == 'approve':
                ok = _approve(p, user)
                note = f'Payment approved. Order #{p.order_id} is paid.' if ok else 'This payment can no longer be approved.'
            elif action == 'reject':
                reason = 'The payment could not be verified.'
                ok = p.reject(rejected_by=user, reason=reason)
                if ok:
                    Notification.create_notification(user=p.user, notification_type='payment_rejected', title='Payment Rejected',
                                                     message=f'Your payment for Order #{p.order_id} was not verified. Reason: {reason}', link=f'/orders/{p.order_id}/pay')
                note = 'Payment rejected.' if ok else 'This payment can no longer be rejected.'
            else:
                return answer('That button is not valid.')
        if chat_id and msg.get('message_id'):
            tg.call('editMessageReplyMarkup', {'chat_id': chat_id, 'message_id': msg['message_id'], 'reply_markup': {'inline_keyboard': []}})
    elif kind == 'c':
        note = tg_client.callback(user, action, obj, chat_id, msg.get('message_id'))
    elif kind in ('m', 'v', 't', 'd', 'u'):
        note = tg_bot.callback(user, kind, action, obj, chat_id)
        if kind == 't' and note and chat_id and msg.get('message_id'):
            tg.call('editMessageReplyMarkup', {'chat_id': chat_id, 'message_id': msg['message_id'], 'reply_markup': {'inline_keyboard': []}})
    else:
        return answer('That button is not valid.')
    answer(note or 'Done.', alert=False)


@api_view(['GET', 'POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def tick(request):
    """Called every few minutes by a free pinger (cron-job.org, UptimeRobot). Keeps the site awake and sends late-order warnings."""
    if not tg_bot.tick_allowed(request):
        return Response({'detail': 'Bad worker key.'}, status=401)
    return Response({'ok': True, **tg_bot.tick()})

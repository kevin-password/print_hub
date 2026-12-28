"""Clients in the Telegram bot: join with one tap, send a file to order, pay, and follow their orders.

Joining: the person taps "Share my phone". Telegram itself vouches for the number, and we only accept the contact
if it belongs to the sender. The number must match exactly one PrintHub account. Staff who join this way are
announced to the admins, who can remove them with one button.
Ordering reuses the website's own endpoints (called in-process), so prices, limits and checks are identical.
"""
import re
from html import escape

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile

from . import telegram as tg
from .permissions import is_admin, is_agent

User = get_user_model()
MAX_BYTES = 10 * 1024 * 1024
EXTS = ('.pdf', '.docx', '.doc', '.txt', '.png', '.jpg', '.jpeg', '.pptx')
BINDINGS = ['none', 'staple', 'spiral']
BIND_NAME = {'none': 'No binding', 'staple': 'Staple', 'spiral': 'Spiral'}


def money(n):
    return f'UGX {int(n or 0):,}'


def _digits9(raw):
    d = ''.join(ch for ch in str(raw or '') if ch.isdigit())
    return d[-9:] if len(d) >= 9 else ''


def _is_staff(user):
    return is_admin(user) or is_agent(user)


# ------------------------------------------------------------------ joining

JOIN_KEYBOARD = {'keyboard': [[{'text': '📱 Share my phone to join', 'request_contact': True}]], 'resize_keyboard': True, 'one_time_keyboard': True}


def join_prompt(chat_id):
    return tg.send(chat_id, '👋 <b>Welcome to PrintHub</b>\nTap the button below to join with your phone number. '
                            'It must be the number on your PrintHub account.\n\nNo account yet? Sign up at printhubug.com first, then come back.',
                   markup=JOIN_KEYBOARD)


def handle_contact(chat_id, sender, contact, private):
    from .models import TelegramLink
    gone = {'remove_keyboard': True}
    if not private:
        return tg.send(chat_id, 'Please join in a private chat with me.', markup=gone)
    if not contact or contact.get('user_id') != sender.get('id'):
        return tg.send(chat_id, 'Please share your OWN phone number with the button, not someone else’s contact.', markup=gone)
    d9 = _digits9(contact.get('phone_number'))
    matches = [u for u in User.objects.filter(is_active=True, phone_number__icontains=d9) if _digits9(u.phone_number) == d9] if d9 else []
    if not matches:
        return tg.send(chat_id, 'I could not find a PrintHub account with that number. Sign up at printhubug.com using this phone number, then tap /start again.', markup=gone)
    if len(matches) > 1:
        return tg.send(chat_id, 'More than one account uses that number, so I cannot tell which is yours. Open PrintHub, go to Profile, and use <b>Link Telegram</b> instead.', markup=gone)
    user = matches[0]
    TelegramLink.objects.filter(tg_user_id=sender['id']).exclude(user=user).delete()      # one Telegram = one account
    TelegramLink.objects.update_or_create(user=user, defaults={'chat_id': chat_id, 'tg_user_id': sender['id'], 'tg_username': sender.get('username', '')})
    tg.send(chat_id, f'✅ You are in, <b>{escape(user.username)}</b>!', markup=gone)
    if _is_staff(user):
        from . import tg_bot
        tg.send(chat_id, *tg_bot.cmd_menu(user))
        tg._fan_out(tg._chats_for('admin'), f'🆕 <b>{escape(user.username)}</b> ({"admin" if is_admin(user) else "agent"}'
                    f'{", " + escape(user.station.name) if getattr(user, "station", None) else ""}) joined the bot by phone.',
                    [[{'text': '🚫 Remove', 'callback_data': f'u:unlink:{user.id}'}]])
    else:
        tg.send(chat_id, *cmd_menu(user))


# ------------------------------------------------------------------ client commands

def cmd_menu(user, arg=''):
    return (f'👋 Hi <b>{escape(user.username)}</b>!\n📄 <b>Send me a file</b> (PDF, Word, PowerPoint, photo) and I will set up a print order.\n'
            '/orders – your latest orders\n/wallet – your wallet balance\n/mute – pause these messages (/unmute to resume)\n/help – this list'), None


def cmd_orders(user, arg=''):
    from orders.models import Order
    items = list(Order.objects.filter(client=user).select_related('station').order_by('-created_at')[:6])
    if not items:
        return 'You have no orders yet. Send me a file to start one.', None
    lines, rows = ['🧾 <b>Your orders</b>'], []
    for o in items:
        lines.append(f'<b>#{o.id}</b> {escape((o.file_name or "")[:26])} · {money(o.total_price)} · {escape(o.get_status_display())}')
        if o.status == 'pending':
            rows.append([{'text': f'💳 Pay #{o.id}', 'callback_data': f'c:pay:{o.id}'}])
    return '\n'.join(lines), rows or None


def cmd_wallet(user, arg=''):
    from . import wallet
    return f'👛 Wallet balance: <b>{money(wallet.balance(user))}</b>\nTop up on the website under Wallet.', None


def cmd_cancel(user, arg=''):
    from .models import TelegramDraft
    TelegramDraft.objects.filter(user=user).delete()
    return 'Cancelled. Send a file whenever you want to print.', None


def cmd_mute(user, arg=''):
    from . import tg_bot
    return tg_bot.cmd_mute(user)


def cmd_unmute(user, arg=''):
    from . import tg_bot
    return tg_bot.cmd_unmute(user)


CLIENT_COMMANDS = {'mute': cmd_mute, 'unmute': cmd_unmute, 'menu': cmd_menu, 'help': cmd_menu, 'orders': cmd_orders, 'wallet': cmd_wallet, 'cancel': cmd_cancel, 'print': cmd_menu}


def run(user, cmd, arg=''):
    fn = CLIENT_COMMANDS.get(cmd)
    return fn(user, arg) if fn else None


# ------------------------------------------------------------------ the order draft

def _draft(chat_id):
    from .models import TelegramDraft
    return TelegramDraft.objects.filter(chat_id=chat_id).first()


def _save(chat_id, user, data):
    from .models import TelegramDraft
    TelegramDraft.objects.update_or_create(chat_id=chat_id, defaults={'user': user, 'data': data})


def _quote(d):
    from .services import build_quote, normalize_options
    opts = normalize_options(order_type='document', page_count=d['pages'], copies=d['copies'], is_color=d['color'],
                             is_double_sided=d['duplex'], binding=d['binding'], paper_size='A4', delivery_type='pickup', file_count=1)
    return build_quote(opts, '', None)['total']


def _panel(d):
    from stations.models import Station
    stations = list(Station.objects.all()[:8])
    st = next((s for s in stations if s.id == d.get('station')), None)
    text = (f'🖨️ <b>{escape(d["name"][:40])}</b> · {d["pages"]} page{"s" if d["pages"] != 1 else ""}\n'
            f'{"🎨 Colour" if d["color"] else "⚫ Black &amp; white"} · {"2-sided" if d["duplex"] else "1-sided"} · {d["copies"]} cop{"y" if d["copies"] == 1 else "ies"} · {BIND_NAME[d["binding"]]}\n'
            f'📍 {escape(st.name) if st else "Choose where to collect"}\n'
            f'💰 <b>{money(_quote(d))}</b>')
    tick = lambda on, label: ('✅ ' if on else '') + label
    rows = [[{'text': tick(not d['color'], 'B&W'), 'callback_data': 'c:col:0'}, {'text': tick(d['color'], 'Colour'), 'callback_data': 'c:col:1'}],
            [{'text': tick(not d['duplex'], '1-sided'), 'callback_data': 'c:dup:0'}, {'text': tick(d['duplex'], '2-sided'), 'callback_data': 'c:dup:1'}],
            [{'text': tick(d['copies'] == n, f'{n}×'), 'callback_data': f'c:cp:{n}'} for n in (1, 2, 3, 5, 10)],
            [{'text': tick(d['binding'] == b, BIND_NAME[b]), 'callback_data': f'c:bind:{i}'} for i, b in enumerate(BINDINGS)]]
    if len(stations) > 1:
        rows.append([{'text': tick(d.get('station') == s.id, s.name[:18]), 'callback_data': f'c:st:{s.id}'} for s in stations[:3]])
    rows.append([{'text': '✅ Place order', 'callback_data': 'c:go:0'}, {'text': '✖ Cancel', 'callback_data': 'c:cancel:0'}])
    return text, rows


def handle_file(chat_id, user, m):
    """A document or photo from a client starts an order."""
    from stations.models import Station
    from .utils import detect_page_count, validate_upload_file
    doc, photo = m.get('document'), m.get('photo')
    if doc:
        name, fid, size = doc.get('file_name') or 'document', doc.get('file_id'), doc.get('file_size') or 0
    elif photo:
        best = photo[-1]
        name, fid, size = 'photo.jpg', best.get('file_id'), best.get('file_size') or 0
    else:
        return None
    if size > MAX_BYTES:
        return tg.send(chat_id, 'That file is over 10 MB. Please use the website for big files.')
    if not name.lower().endswith(EXTS):
        return tg.send(chat_id, 'I can print PDF, Word, PowerPoint, text and photos. Please send one of those.')
    data = tg.download(fid)
    if not data:
        return tg.send(chat_id, 'I could not get that file. Please send it again.')
    up = SimpleUploadedFile(name, data)
    problem = validate_upload_file(up)
    if problem:
        return tg.send(chat_id, f'That file cannot be printed: {escape(problem)}')
    pages, _ = detect_page_count(up)
    stations = list(Station.objects.all()[:2])
    d = {'file_id': fid, 'name': name, 'pages': int(pages), 'color': False, 'duplex': False, 'copies': 1, 'binding': 'none',
         'station': stations[0].id if len(stations) == 1 else None, 'step': 'options'}
    _save(chat_id, user, d)
    return tg.send(chat_id, *_panel(d))


def _call_view(view, user, data=None, files=None, args=()):
    from rest_framework.test import APIRequestFactory, force_authenticate
    f = APIRequestFactory()
    req = f.post('/', {**(data or {}), **(files or {})}, format='multipart' if files else 'json')
    force_authenticate(req, user=user)
    return view(req, *args)


def _pay_panel(o):
    from . import wallet
    return (f'🧾 Order <b>#{o.id}</b> · {money(o.total_price)}\nHow would you like to pay?',
            [[{'text': f'👛 Wallet ({money(wallet.balance(o.client))})', 'callback_data': f'c:wallet:{o.id}'}],
             [{'text': 'MTN MoMo', 'callback_data': f'c:mtn:{o.id}'}, {'text': 'Airtel Money', 'callback_data': f'c:airtel:{o.id}'}]])


def _place(chat_id, user, d):
    from .views_orders import orders_collection
    data = tg.download(d['file_id'])
    if not data:
        return None, 'I lost that file. Please send it again.'
    files = {'files': SimpleUploadedFile(d['name'], data)}
    body = {'station': d['station'], 'copies': d['copies'], 'is_color': 'true' if d['color'] else 'false',
            'is_double_sided': 'true' if d['duplex'] else 'false', 'binding': d['binding'], 'page_count': d['pages'], 'paper_size': 'A4'}
    r = _call_view(orders_collection, user, body, files)
    if r.status_code != 201:
        return None, str((r.data or {}).get('detail') or 'The order could not be placed.')
    return r.data['orders'][0]['id'], None


def callback(user, action, obj, chat_id, message_id):
    """c: buttons. Returns the small popup text ('' for none)."""
    from orders.models import Order
    from .models import TelegramDraft
    if action == 'cancel':
        TelegramDraft.objects.filter(chat_id=chat_id).delete()
        if message_id:
            tg.edit(chat_id, message_id, 'Cancelled.')
        return ''
    if action in ('pay', 'wallet', 'mtn', 'airtel'):
        o = Order.objects.select_related('client', 'station').filter(pk=obj, client=user).first()
        if not o:
            return 'Order not found.'
        if o.status != 'pending':
            return f'This order is already {o.get_status_display().lower()}.'
        if action == 'pay':
            tg.send(chat_id, *_pay_panel(o))
            return ''
        if action == 'wallet':
            from .views_more import pay_with_wallet
            r = _call_view(pay_with_wallet, user, {}, args=(o.id,))
            msg = str((r.data or {}).get('detail') or 'Done.')
            if message_id and r.status_code == 200:
                tg.edit(chat_id, message_id, '✅ ' + escape(msg))
            return msg[:180]
        from finances.models import MerchantSettings
        merchant = MerchantSettings.get_merchant(action)
        if not merchant:
            return f'{action.upper()} is not set up yet. Choose another way to pay.'
        _save(chat_id, user, {'step': 'sms', 'order': o.id, 'method': action})
        tg.send(chat_id, f'📲 Send <b>{money(o.total_price)}</b> by {"MTN MoMo" if action == "mtn" else "Airtel Money"} to\n'
                         f'<b>{escape(merchant.merchant_phone)}</b> ({escape(merchant.merchant_name)}).\n\n'
                         'Then <b>paste the confirmation SMS here</b> and I will check it. Send /cancel to stop.')
        return ''
    d = (_draft(chat_id) or None)
    if not d or d.user_id != user.id or d.data.get('step') != 'options':
        return 'This order is no longer open. Send the file again.'
    data = d.data
    if action == 'col':
        data['color'] = bool(obj)
    elif action == 'dup':
        data['duplex'] = bool(obj)
    elif action == 'cp' and 1 <= obj <= 100:
        data['copies'] = obj
    elif action == 'bind' and 0 <= obj < len(BINDINGS):
        data['binding'] = BINDINGS[obj]
    elif action == 'st':
        from stations.models import Station
        if Station.objects.filter(pk=obj).exists():
            data['station'] = obj
    elif action == 'go':
        if not data.get('station'):
            return 'Choose where to collect first.'
        try:
            order_id, err = _place(chat_id, user, data)
        except Exception:
            tg.logger.exception('Placing an order from Telegram failed')
            order_id, err = None, 'Something went wrong placing the order. Please try again, or use the website.'
        if err:
            return err[:180]
        TelegramDraft.objects.filter(chat_id=chat_id).delete()
        o = Order.objects.select_related('client', 'station').get(pk=order_id)
        if message_id:
            tg.edit(chat_id, message_id, f'✅ Order <b>#{o.id}</b> placed.')
        tg.send(chat_id, *_pay_panel(o))
        return ''
    else:
        return 'That button is not valid.'
    _save(chat_id, user, data)
    if message_id:
        tg.edit(chat_id, message_id, *_panel(data))
    return ''


def handle_text(chat_id, user, text):
    """A client's plain message. Returns True if it was the payment SMS we were waiting for."""
    d = _draft(chat_id)
    if not d or d.user_id != user.id or d.data.get('step') != 'sms':
        return False
    from .views_payments import extract_transaction, submit_payment
    method, oid = d.data['method'], d.data['order']
    ex = _call_view(extract_transaction, user, {'message': text, 'payment_method': method})
    tx = (ex.data or {}).get('transaction_id')
    if not (ex.data or {}).get('is_valid'):
        tg.send(chat_id, 'I could not find the transaction ID in that message. Paste the whole SMS from MTN or Airtel, exactly as it arrived.')
        return True
    r = _call_view(submit_payment, user, {'payment_method': method, 'customer_phone': user.phone_number or '', 'transaction_id': tx,
                                          'transaction_message': text}, args=(oid,))
    detail = str((r.data or {}).get('detail') or 'Done.')
    if r.status_code in (200, 201, 409):
        from .models import TelegramDraft
        TelegramDraft.objects.filter(chat_id=chat_id).delete()
    tg.send(chat_id, ('✅ ' if r.status_code in (200, 201) else '⚠️ ') + escape(detail))
    return True

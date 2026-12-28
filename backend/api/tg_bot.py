"""The PrintHub staff bot: commands, menus, search, and the automatic late-order and daily-summary messages.

Everything here runs for a LINKED staff member only. Admins see the whole business, agents only their own station.
Replies are (text, buttons) pairs; the webhook sends them.
"""
import hmac
import os
from datetime import timedelta
from html import escape

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from . import telegram as tg
from .permissions import is_admin, is_agent

User = get_user_model()
LIVE = ('paid', 'printing', 'ready')
ICON = {'pending': '🕓', 'paid': '💵', 'printing': '🖨️', 'in_transit': '🛵', 'ready': '📦', 'collected': '✅', 'cancelled': '✖️'}

COMMANDS_STAFF = [
    ('menu', 'Open the main menu'), ('queue', 'Orders waiting to print or collect'), ('today', 'Today at a glance'),
    ('week', 'Last 7 days'), ('find', 'Find an order or client: /find 0771234567'), ('order', 'Show one order: /order 123'),
    ('issues', 'Open problem reports'), ('overdue', 'Orders running late'), ('file', 'Get the document: /file 123'), ('printing', 'Start an order: /printing 123'),
    ('ready', 'Mark ready: /ready 123'), ('collected', 'Mark collected: /collected 123'), ('mute', 'Pause my alerts'),
    ('unmute', 'Turn my alerts back on'), ('whoami', 'Who am I on PrintHub'), ('help', 'List commands'),
]
COMMANDS_ADMIN = [
    ('pending', 'Payments and top-ups to approve'), ('stats', 'Business numbers'), ('status', 'Is everything running?'),
    ('wallet', 'A client wallet: /wallet username'), ('cares', 'PrintHub Cares fund'),
]


def is_staff(user):
    return is_admin(user) or is_agent(user)


def money(n):
    return f'UGX {int(n or 0):,}'


def _start_of_day(days_back=0):
    now = timezone.localtime()
    return now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days_back)


def _orders(user):
    from orders.models import Order
    qs = Order.objects.select_related('client', 'station')
    if is_admin(user):
        return qs
    return qs.filter(station_id=user.station_id) if user.station_id else qs.none()


def _paid_today(user, since):
    return _orders(user).filter(Q(paid_at__gte=since) | Q(paid_at__isnull=True, created_at__gte=since)).exclude(status__in=['pending', 'cancelled'])


def _line(o):
    return (f'{ICON.get(o.status, "•")} <b>#{o.id}</b> {escape((o.file_name or "")[:30])} · {money(o.total_price)} · '
            f'{escape(o.client.username)}' + (f' · {escape(o.station.name)}' if o.station_id else ''))


def _next_button(o):
    nxt = {'paid': ('▶️ Start', 'printing'), 'printing': ('✅ Ready', 'ready'), 'ready': ('📦 Collected', 'collected')}.get(o.status)
    return {'text': f'{nxt[0]} #{o.id}', 'callback_data': f'o:{nxt[1]}:{o.id}'} if nxt else None


def _order_buttons(orders, extra_view=True):
    rows = []
    for o in orders[:8]:
        row = [b for b in (_next_button(o),) if b]
        if extra_view:
            row.append({'text': f'🔍 #{o.id}', 'callback_data': f'v:o:{o.id}'})
            row.append({'text': '📄', 'callback_data': f'd:file:{o.id}'})
        if row:
            rows.append(row)
    return rows


def _menu_buttons(user):
    rows = [[{'text': '📋 Queue', 'callback_data': 'm:queue:0'}, {'text': '📊 Today', 'callback_data': 'm:today:0'}],
            [{'text': '⏰ Late', 'callback_data': 'm:overdue:0'}, {'text': '⚠️ Problems', 'callback_data': 'm:issues:0'}]]
    if is_admin(user):
        rows.insert(1, [{'text': '💰 To approve', 'callback_data': 'm:pending:0'}, {'text': '📈 Numbers', 'callback_data': 'm:stats:0'}])
        rows.append([{'text': '🩺 Health', 'callback_data': 'm:status:0'}, {'text': '💚 Cares', 'callback_data': 'm:cares:0'}])
    return rows


# ------------------------------------------------------------------ commands

def cmd_menu(user, arg=''):
    return f'👋 <b>PrintHub</b> · {escape(user.username)} ({"admin" if is_admin(user) else "agent"})\nChoose something, or just type an order number or a phone number.', _menu_buttons(user)


def cmd_help(user, arg=''):
    lines = [f'/{c} – {d}' for c, d in COMMANDS_STAFF]
    if is_admin(user):
        lines += [f'/{c} – {d}' for c, d in COMMANDS_ADMIN]
    return '<b>What I can do</b>\n' + '\n'.join(lines) + '\n\nTip: type an order number like <code>123</code> or a client phone to look it up.', None


def cmd_queue(user, arg=''):
    qs = _orders(user).filter(status__in=LIVE).order_by('created_at')
    total = qs.count()
    orders = list(qs[:8])
    if not orders:
        return '🎉 Nothing waiting. The queue is empty.', _menu_buttons(user)[:1]
    head = f'📋 <b>Queue</b> · {total} order{"s" if total != 1 else ""}' + (' (first 8)' if total > 8 else '')
    return head + '\n' + '\n'.join(_line(o) for o in orders), _order_buttons(orders)


def cmd_order(user, arg=''):
    arg = (arg or '').lstrip('#').strip()
    if not arg.isdigit():
        return 'Send an order number, for example <code>/order 123</code>.', None
    o = _orders(user).select_related('delivery_zone').filter(pk=int(arg)).first()
    if not o:
        return f'No order #{arg} found{"" if is_admin(user) else " at your station"}.', None
    where = f'Delivery: {o.delivery_zone.name}' if o.delivery_type == 'delivery' and o.delivery_zone else (f'Collect at {o.station.name}' if o.station else 'No station')
    text = (f'{ICON.get(o.status, "•")} <b>Order #{o.id}</b> · {escape(o.get_status_display())}\n{escape(o.file_name or "")}\n'
            f'{o.copies} × {o.page_count} pages · {"Colour" if o.is_color else "Black &amp; white"}{" · 2-sided" if o.is_double_sided else ""} · {escape(o.paper_size or "")}\n'
            f'{escape(where)}\nTotal {money(o.total_price)}\nClient {escape(o.client.username)}'
            + (f' · {escape(o.client.phone_number)}' if o.client.phone_number else '')
            + f'\nPlaced {timezone.localtime(o.created_at):%d %b %H:%M}')
    b = _next_button(o)
    rows = ([[b]] if b else []) + [[{'text': '📄 Get the file', 'callback_data': f'd:file:{o.id}'}]]
    return text, rows


def _client_orders_text(user, clients):
    from orders.models import Order
    out, orders = [], []
    for c in clients[:3]:
        qs = _orders(user).filter(client=c).order_by('-created_at')[:4]
        info = f'👤 <b>{escape(c.username)}</b>' + (f' · {escape(c.phone_number)}' if c.phone_number else '')
        if is_admin(user):
            from . import wallet
            info += f' · wallet {money(wallet.balance(c))}'
        out.append(info)
        for o in qs:
            out.append('   ' + _line(o))
            orders.append(o)
    return out, orders


def cmd_find(user, arg=''):
    q = (arg or '').strip().lstrip('#')
    if len(q) < 2:
        return 'Tell me what to look for: an order number, a phone number or a username. Example: <code>/find 0771234567</code>', None
    if q.isdigit() and len(q) <= 7:
        return cmd_order(user, q)
    digits = ''.join(ch for ch in q if ch.isdigit())
    cond = Q(username__icontains=q) | Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
    if len(digits) >= 6:
        cond |= Q(phone_number__icontains=digits[-9:])
    clients = list(User.objects.filter(cond, role='client').order_by('-last_login', '-id')[:3])
    if not clients:
        return f'Nobody found for “{escape(q)}”.', None
    lines, orders = _client_orders_text(user, clients)
    return '🔎 <b>Found</b>\n' + '\n'.join(lines), (_order_buttons(orders) or None)


def cmd_today(user, arg=''):
    qs = _paid_today(user, _start_of_day())
    agg = qs.aggregate(n=Count('id'), money=Sum('total_price'))
    live = _orders(user).filter(status__in=LIVE).count()
    lines = [f'📊 <b>Today</b> ({timezone.localtime():%a %d %b})', f'Orders paid: <b>{agg["n"] or 0}</b>', f'Money in: <b>{money(agg["money"])}</b>', f'Still in the queue: {live}']
    if is_admin(user):
        by = qs.values('station__name').annotate(n=Count('id'), m=Sum('total_price')).order_by('-m')
        rows = [f'   {escape(r["station__name"] or "No station")}: {r["n"]} · {money(r["m"])}' for r in by[:6]]
        if rows:
            lines += ['', '<b>By station</b>'] + rows
    return '\n'.join(lines), None


def cmd_week(user, arg=''):
    lines, total_n, total_m = ['📅 <b>Last 7 days</b>'], 0, 0
    for d in range(6, -1, -1):
        start = _start_of_day(d)
        agg = _paid_today(user, start).filter(Q(paid_at__lt=start + timedelta(days=1)) | Q(paid_at__isnull=True, created_at__lt=start + timedelta(days=1))).aggregate(n=Count('id'), m=Sum('total_price'))
        n, m = agg['n'] or 0, agg['m'] or 0
        total_n, total_m = total_n + n, total_m + m
        bar = '█' * min(n, 12)
        lines.append(f'{start:%a %d}: {n:>3} · {money(m)} {bar}')
    lines.append(f'\n<b>Total {total_n} orders · {money(total_m)}</b>')
    return '\n'.join(lines), None


def _overdue(user=None, station_id=None):
    out = []
    qs = _orders(user) if user else _orders_all()
    if station_id:
        qs = qs.filter(station_id=station_id)
    now = timezone.now()
    for o in qs.filter(status__in=('paid', 'printing'), paid_at__isnull=False).order_by('paid_at'):
        due = o.paid_at + timedelta(minutes=(o.sla_minutes or 120) + (o.postponed_minutes or 0))
        if due < now:
            out.append((o, int((now - due).total_seconds() // 60)))
    return out


def _orders_all():
    from orders.models import Order
    return Order.objects.select_related('client', 'station')


def cmd_overdue(user, arg=''):
    late = _overdue(user)
    if not late:
        return '✅ Nothing is running late.', None
    lines = [f'⏰ <b>Running late</b> · {len(late)}'] + [f'{_line(o)}\n    late by {m // 60}h {m % 60}m' if m >= 60 else f'{_line(o)}\n    late by {m} min' for o, m in late[:8]]
    return '\n'.join(lines), _order_buttons([o for o, _ in late])


def cmd_issues(user, arg=''):
    from .models import OrderIssue
    from .views_more import ISSUE_KINDS
    qs = OrderIssue.objects.filter(status='open').select_related('order', 'user')
    if not is_admin(user):
        qs = qs.filter(order__station_id=user.station_id) if user.station_id else qs.none()
    items = list(qs[:8])
    if not items:
        return '🙌 No open problem reports.', None
    lines = [f'⚠️ <b>Open problems</b> · {qs.count()}']
    for i in items:
        lines.append(f'<b>#{i.order_id}</b> {escape(ISSUE_KINDS.get(i.kind, i.kind))} · {escape(i.user.username)}\n   {escape((i.message or "")[:90])}')
    lines.append('\nReply to these in PrintHub → Admin → Problems.' if is_admin(user) else '\nTell an admin to resolve these.')
    return '\n'.join(lines), None


def cmd_pending(user, arg=''):
    if not is_admin(user):
        return 'Only admins can approve payments.', None
    from payments.models import Payment
    from .models import TopUp
    pays = list(Payment.objects.filter(status='pending').select_related('user').order_by('created_at')[:6])
    tops = list(TopUp.objects.filter(status='pending').select_related('user').order_by('created_at')[:6])
    if not pays and not tops:
        return '✅ Nothing to approve right now.', None
    lines, rows = ['💰 <b>Waiting for you</b>'], []
    for p in pays:
        lines.append(f'Order #{p.order_id} · {money(p.amount)} · {escape(p.get_payment_method_display())} · {escape(p.user.username)}\n   <code>{escape(p.transaction_id or "")}</code>')
        rows.append([{'text': f'✅ Order #{p.order_id}', 'callback_data': f'p:approve:{p.id}'}, {'text': '❌', 'callback_data': f'p:reject:{p.id}'}])
    for t in tops:
        lines.append(f'Wallet top-up · {money(t.amount)} · {escape(t.user.username)}\n   <code>{escape(t.transaction_id or "")}</code>')
        rows.append([{'text': f'✅ Top-up {money(t.amount)}', 'callback_data': f't:approve:{t.id}'}, {'text': '❌', 'callback_data': f't:reject:{t.id}'}])
    return '\n'.join(lines), rows


def cmd_stats(user, arg=''):
    if not is_admin(user):
        return 'Only admins can see business numbers.', None
    from orders.models import Order
    from .models import CareDonation, WalletTxn
    month = _start_of_day().replace(day=1)
    done = Order.objects.exclude(status__in=['pending', 'cancelled'])
    m = done.filter(Q(paid_at__gte=month) | Q(paid_at__isnull=True, created_at__gte=month)).aggregate(n=Count('id'), s=Sum('total_price'), p=Sum('profit'))
    week_new = User.objects.filter(role='client', date_joined__gte=_start_of_day(7)).count()
    float_ = WalletTxn.objects.aggregate(s=Sum('amount'))['s'] or 0
    care = CareDonation.objects.filter(status='confirmed').aggregate(s=Sum('amount'))['s'] or 0
    text = (f'📈 <b>Numbers</b>\n<b>This month</b>: {m["n"] or 0} orders · {money(m["s"])} · profit {money(m["p"])}\n'
            f'<b>All time</b>: {done.count()} orders · {money(done.aggregate(s=Sum("total_price"))["s"])}\n'
            f'<b>Clients</b>: {User.objects.filter(role="client").count()} (+{week_new} this week)\n'
            f'<b>Wallet money held</b>: {money(float_)}\n<b>Cares fund raised</b>: {money(care)}')
    return text, None


def cmd_status(user, arg=''):
    if not is_admin(user):
        return 'Only admins can see this.', None
    from orders.models import SystemSettings
    from payments.models import Payment
    from .models import OutboxEmail, TelegramChat, TelegramLink, TopUp, WhatsAppQueue
    from .whatsapp import worker_online
    s = SystemSettings.load()
    tick = cache.get('tg_tick')
    ok = lambda b: '🟢' if b else '🔴'
    lines = ['🩺 <b>Health</b>',
             f'{ok(not s.is_paused)} Orders {"are open" if not s.is_paused else "are PAUSED: " + escape(s.pause_reason or "no reason given")}',
             f'{ok(worker_online())} WhatsApp sender {"online" if worker_online() else "offline (messages wait)"}',
             f'{"🟢" if tick else "🟡"} Reminder pinger {"ran " + str(int((timezone.now().timestamp() - tick) // 60)) + " min ago" if tick else "has not been seen yet"}',
             f'📧 Emails waiting: {OutboxEmail.objects.filter(status="pending").count()} · 💬 WhatsApp waiting: {WhatsAppQueue.objects.filter(status="pending").count()}',
             f'💰 To approve: {Payment.objects.filter(status="pending").count()} payments · {TopUp.objects.filter(status="pending").count()} top-ups',
             f'⏰ Late orders: {len(_overdue(user))}',
             f'💬 Telegram: {TelegramLink.objects.count()} staff linked · {TelegramChat.objects.count()} groups']
    return '\n'.join(lines), None


def cmd_wallet(user, arg=''):
    if not is_admin(user):
        return 'Only admins can look at wallets.', None
    q = (arg or '').strip()
    if not q:
        return 'Say whose wallet: <code>/wallet username</code> or a phone number.', None
    from . import wallet
    from .models import WalletTxn
    digits = ''.join(ch for ch in q if ch.isdigit())
    cond = Q(username__iexact=q)
    if len(digits) >= 6:
        cond |= Q(phone_number__icontains=digits[-9:])
    c = User.objects.filter(cond).first()
    if not c:
        return f'No client matches “{escape(q)}”.', None
    rows = [f'{t.created_at:%d %b} · {"+" if t.amount > 0 else ""}{int(t.amount):,} · {escape(t.kind)}' for t in WalletTxn.objects.filter(user=c)[:5]]
    return f'👛 <b>{escape(c.username)}</b>\nBalance {money(wallet.balance(c))}\n' + ('\n'.join(rows) if rows else 'No wallet activity yet.'), None


def cmd_cares(user, arg=''):
    if not is_admin(user):
        return 'Only admins can see the fund.', None
    from .models import CareDonation, CareSpend
    ok = CareDonation.objects.filter(status='confirmed').aggregate(s=Sum('amount'))['s'] or 0
    pend = CareDonation.objects.filter(status='pending')
    spent = CareSpend.objects.aggregate(s=Sum('amount'))['s'] or 0
    return (f'💚 <b>PrintHub Cares</b>\nRaised {money(ok)}\nSpent on children {money(spent)}\nIn the fund {money(ok - spent)}\n'
            f'Gifts waiting to be confirmed: {pend.count()} ({money(pend.aggregate(s=Sum("amount"))["s"])})'), None


def cmd_mute(user, arg=''):
    from .models import TelegramLink
    TelegramLink.objects.filter(user=user).update(muted=True)
    return '🔕 Alerts paused for you. Send /unmute to get them back. You can still use every command.', None


def cmd_unmute(user, arg=''):
    from .models import TelegramLink
    TelegramLink.objects.filter(user=user).update(muted=False)
    return '🔔 Alerts are back on.', None


def send_order_file(user, order_id, chat_id):
    """Sends the customer's document into the chat. Agents only get their own station's files."""
    import os
    o = _orders(user).filter(pk=order_id).first()
    if not o or not o.file:
        return 'Order or file not found.'
    try:
        with o.file.open('rb') as fh:
            data = fh.read(45 * 1024 * 1024 + 1)
    except Exception:
        return 'That file is temporarily unavailable.'
    if len(data) > 45 * 1024 * 1024:
        return 'That file is too big for Telegram. Download it from the website.'
    r = tg.send_document(chat_id, os.path.basename(o.file.name or f'order_{o.id}'), data,
                         f'📄 Order #{o.id} · {escape(o.client.username)} · {o.copies} × {o.page_count} pages')
    return '' if r.get('ok') else 'Telegram would not accept the file.'


def _set_status(status):
    def fn(user, arg=''):
        from orders.utils import apply_order_status_change
        arg = (arg or '').lstrip('#').strip()
        if not arg.isdigit():
            return f'Say which order, for example <code>/{status} 123</code>.', None
        o = _orders(user).filter(pk=int(arg)).first()
        if not o:
            return f'No order #{arg} found{"" if is_admin(user) else " at your station"}.', None
        changed = apply_order_status_change(o, status, user)
        return (f'Order #{o.id}: {o.get_status_display()}' if changed else f'Order #{o.id} is already {o.get_status_display()}.'), None
    return fn


def cmd_file(user, arg=''):
    arg = (arg or '').lstrip('#').strip()
    if not arg.isdigit():
        return 'Say which order, for example <code>/file 123</code>.', None
    return None, arg


COMMANDS = {'printing': _set_status('printing'), 'ready': _set_status('ready'), 'collected': _set_status('collected'),'menu': cmd_menu, 'help': cmd_help, 'queue': cmd_queue, 'order': cmd_order, 'find': cmd_find, 'today': cmd_today,
            'week': cmd_week, 'overdue': cmd_overdue, 'issues': cmd_issues, 'pending': cmd_pending, 'stats': cmd_stats,
            'status': cmd_status, 'wallet': cmd_wallet, 'cares': cmd_cares, 'mute': cmd_mute, 'unmute': cmd_unmute}


def run(user, cmd, arg=''):
    """Returns (text, buttons) for a command, or None if it is not one of ours."""
    fn = COMMANDS.get(cmd)
    if not fn and cmd != 'file':
        return None
    if not (is_admin(user) or is_agent(user)):
        return 'This bot is for PrintHub staff.', None
    return fn(user, arg) if fn else cmd_file(user, arg)


def free_text(user, text):
    """A plain message in a private chat: an order number or a search."""
    text = (text or '').strip()
    if not text or not (is_admin(user) or is_agent(user)):
        return None
    if text.lstrip('#').isdigit() and len(text.lstrip('#')) <= 7:
        return cmd_order(user, text)
    return cmd_find(user, text) if len(text) >= 2 else cmd_menu(user)


def setup_commands():
    tg.call('setMyCommands', {'commands': [{'command': c, 'description': d[:250]} for c, d in COMMANDS_STAFF + COMMANDS_ADMIN]})


# ------------------------------------------------------------------ buttons

def callback(user, kind, action, obj, chat_id):
    """Handles m: (menu), v: (view an order) and t: (wallet top-up) buttons. Returns the small popup text."""
    if kind in ('m', 'v') and not (is_admin(user) or is_agent(user)):
        return 'Only staff can do this.'
    if kind == 'm':
        res = run(user, action)
        if res:
            tg.send(chat_id, *res)
        return ''
    if kind == 'v':
        tg.send(chat_id, *cmd_order(user, str(obj)))
        return ''
    if kind == 'd':
        if not (is_admin(user) or is_agent(user)):
            return 'Only staff can do this.'
        return send_order_file(user, obj, chat_id)
    if kind == 'u':
        if not is_admin(user):
            return 'Only admins can do this.'
        from .models import TelegramLink
        TelegramLink.objects.filter(user_id=obj).delete()
        return 'Removed. They can join again with their phone.'
    if kind == 't':
        if not is_admin(user):
            return 'Only admins can approve top-ups.'
        from .audit import audit
        from .models import TopUp
        from .views_more import _credit_topup, _notify
        with transaction.atomic():
            t = TopUp.objects.select_for_update().select_related('user').filter(pk=obj).first()
            if not t:
                return 'Top-up not found.'
            if t.status != 'pending':
                return 'This top-up was already handled.'
            if action == 'approve':
                _credit_topup(t, user)
                audit(user, 'wallet.topup_approve', f'topup #{t.pk}', f'{t.amount} UGX for {t.user.username} (Telegram)')
                return f'Added {money(t.amount)} to {t.user.username}.'
            if action == 'reject':
                reason = 'The payment could not be verified.'
                t.status, t.reason, t.decided_by, t.decided_at = 'rejected', reason, user, timezone.now()
                t.save()
                _notify(t.user, 'Top-up not confirmed', f'Your top-up was not confirmed: {reason}', '/wallet')
                audit(user, 'wallet.topup_reject', f'topup #{t.pk}', reason + ' (Telegram)')
                return 'Top-up rejected.'
        return 'That button is not valid.'
    return 'That button is not valid.'


# ------------------------------------------------------------------ automatic messages (called by the pinger)

def _once(key):
    """True the first time a key is seen. The unique column makes this safe if two pings arrive together."""
    from .models import TelegramNote
    try:
        with transaction.atomic():
            TelegramNote.objects.create(key=key)
        return True
    except IntegrityError:
        return False


def tick():
    """Runs every few minutes. Warns about late orders and forgotten payments, and sends one summary each evening."""
    from orders.models import SystemSettings
    from payments.models import Payment
    from .models import TelegramNote
    cache.set('tg_tick', timezone.now().timestamp(), 3600)
    from . import momo
    result = {'late': 0, 'stale': 0, 'digest': False, 'momo': momo.settle_pending()}
    if not tg.configured():
        return result
    TelegramNote.objects.filter(created_at__lt=timezone.now() - timedelta(days=14)).delete()
    if not SystemSettings.load().is_paused:
        for o, mins in _overdue():
            if _once(f'late:{o.id}'):
                text = f'⏰ <b>Order #{o.id} is late</b> by {mins // 60}h {mins % 60}m\n{escape(o.file_name or "")} · {escape(o.client.username)} · {escape(o.get_status_display())}'
                btn = _next_button(o)
                tg._fan_out(tg._chats_for('station', o.station_id), text, [[btn]] if btn else None)
                result['late'] += 1
    for p in Payment.objects.filter(status='pending', created_at__lt=timezone.now() - timedelta(minutes=15)).select_related('user')[:10]:
        if _once(f'stale:{p.id}'):
            tg._fan_out(tg._chats_for('admin'), f'🔔 <b>Still waiting</b>: payment for order #{p.order_id}, {money(p.amount)} from {escape(p.user.username)}, has been pending 15+ minutes.',
                        [[{'text': '✅ Approve', 'callback_data': f'p:approve:{p.id}'}, {'text': '❌ Reject', 'callback_data': f'p:reject:{p.id}'}]])
            result['stale'] += 1
    now = timezone.localtime()
    if now.hour >= int(os.environ.get('TELEGRAM_DIGEST_HOUR', '20')) and _once(f'digest:{now:%Y-%m-%d}'):
        class _Admin:                       # the summary is business-wide, like an admin's /today
            role, is_superuser, is_staff, station_id, is_authenticated = 'admin', False, True, None, True
        text = cmd_today(_Admin)[0] + '\n\n' + cmd_pending_count()
        tg._fan_out(tg._chats_for('admin'), '🌙 <b>Evening summary</b>\n' + text)
        result['digest'] = True
    return result


def cmd_pending_count():
    from payments.models import Payment
    from .models import TopUp
    return f'💰 Still to approve: {Payment.objects.filter(status="pending").count()} payments, {TopUp.objects.filter(status="pending").count()} top-ups\n⚠️ Open problems: ' + str(_open_issues())


def _open_issues():
    from .models import OrderIssue
    return OrderIssue.objects.filter(status='open').count()


def tick_allowed(request):
    """The pinger proves itself with the worker key: header X-Worker-Key, or ?k= for pingers that cannot send headers."""
    key = os.environ.get('WORKER_KEY', '')
    got = request.headers.get('X-Worker-Key', '') or request.GET.get('k', '')
    return bool(key) and hmac.compare_digest(key.encode(), got.encode())

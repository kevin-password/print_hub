from django.conf import settings
from django.db import models


class WhatsAppOptIn(models.Model):
    """A client's choice to receive order updates on WhatsApp (uses the phone number on their profile)."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='whatsapp_optin')
    enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.user} ({"on" if self.enabled else "off"})'


class AuditLog(models.Model):
    """Who did what, and when. Written by staff and admin actions; read by admins."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='audit_entries')
    action = models.CharField(max_length=60, db_index=True)
    target = models.CharField(max_length=120, blank=True)
    detail = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.created_at:%Y-%m-%d %H:%M} {self.actor} {self.action} {self.target}'


class LoyaltyRedemption(models.Model):
    """A free-print reward that was used on an order (one reward per 10 collected orders)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='loyalty_redemptions')
    order = models.OneToOneField('orders.Order', null=True, blank=True, on_delete=models.SET_NULL, related_name='loyalty_redemption')
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)


class ClassLink(models.Model):
    """A shareable link so a whole class can print the same file, each person paying for their own copy."""
    code = models.CharField(max_length=12, unique=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='class_links')
    source_order = models.ForeignKey('orders.Order', on_delete=models.CASCADE, related_name='class_links')
    title = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)
    uses = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class WalletTxn(models.Model):
    """One line in a client's prepaid wallet. Balance = sum of amounts (credits positive, spends negative)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='wallet_txns')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    kind = models.CharField(max_length=20)          # topup, spend, refund, adjust
    ref = models.CharField(max_length=60, blank=True)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']


class TopUp(models.Model):
    """A request to add money to the wallet, confirmed the same way as an order payment (pasted SMS)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='topups')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_method = models.CharField(max_length=10)
    customer_phone = models.CharField(max_length=20, blank=True)
    transaction_id = models.CharField(max_length=100)
    transaction_message = models.TextField(blank=True)
    merchant_phone = models.CharField(max_length=15, blank=True)
    merchant_name = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=10, default='pending')     # pending, approved, rejected
    reason = models.CharField(max_length=200, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']


class OrderIssue(models.Model):
    """A client's report that a finished order has a problem."""
    order = models.ForeignKey('orders.Order', on_delete=models.CASCADE, related_name='issues')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='order_issues')
    kind = models.CharField(max_length=20)          # blurry, missing, wrong, damaged, other
    message = models.TextField(blank=True)
    status = models.CharField(max_length=10, default='open')       # open, resolved, rejected
    response = models.CharField(max_length=300, blank=True)
    credit = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']


class Invoice(models.Model):
    """Bill an order to a department instead of paying by mobile money."""
    order = models.OneToOneField('orders.Order', on_delete=models.CASCADE, related_name='invoice')
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='invoices')
    department = models.CharField(max_length=120)
    contact = models.CharField(max_length=120, blank=True)
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, default='requested')  # requested, approved, settled, rejected
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    settled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']


class DropPeer(models.Model):
    """A browser tab that is open on the Nearby share page. Short-lived: rows are removed when stale."""
    public_id = models.CharField(max_length=32, unique=True)
    secret = models.CharField(max_length=64)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name='drop_peers')   # empty for guests
    name = models.CharField(max_length=40)
    group = models.CharField(max_length=80, db_index=True)
    last_seen = models.DateTimeField(db_index=True)


class DropSignal(models.Model):
    """A small message passed between two devices so they can set up a direct connection. Never carries files."""
    to_peer = models.CharField(max_length=32, db_index=True)
    from_peer = models.CharField(max_length=32)
    kind = models.CharField(max_length=20)
    payload = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']


class EmailOptOut(models.Model):
    """A person who does not want announcement emails. Order and payment emails are not affected."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='email_optout')
    created_at = models.DateTimeField(auto_now_add=True)


class BulkEmail(models.Model):
    """One 'email everyone' campaign. `cursor` is the last user id sent to, so a paused campaign can resume."""
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='bulk_emails')
    subject = models.CharField(max_length=150)
    body = models.TextField()
    audience = models.CharField(max_length=10, default='all')       # all, clients, agents
    total = models.PositiveIntegerField(default=0)
    sent = models.PositiveIntegerField(default=0)
    cursor = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, default='sending')     # sending, paused, error, done
    note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class EmailQuota(models.Model):
    """How many emails were sent through Resend on one (UTC) day, to stay inside the plan's daily limit."""
    day = models.DateField(unique=True)
    count = models.PositiveIntegerField(default=0)


class OutboxEmail(models.Model):
    """An email the site wanted to send. An admin sends it by hand from their own mail app, then marks it sent."""
    to = models.CharField(max_length=254)
    subject = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    html = models.TextField(blank=True)
    bcc = models.TextField(blank=True)          # announcement batches: many hidden recipients in one message
    kind = models.CharField(max_length=10, default='other', db_index=True)   # reset, order, announce, other
    tries = models.PositiveSmallIntegerField(default=0)        # failed automatic sends
    error = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=8, default='pending', db_index=True)   # pending, sent
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        ordering = ['-created_at']


class WhatsAppQueue(models.Model):
    """A WhatsApp message waiting for the sender program (whatsapp-gateway) to pick it up and send it."""
    phone = models.CharField(max_length=20)
    text = models.TextField()
    status = models.CharField(max_length=8, default='pending', db_index=True)   # pending, claimed, sent, failed, expired
    tries = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['id']


# ---------------------------------------------------------------- PrintHub Cares (child education fund)

class CareSettings(models.Model):
    """One row: the words and numbers on the public Impact page."""
    title = models.CharField(max_length=80, default='PrintHub Cares')
    tagline = models.CharField(max_length=200, default='Helping children in Kabale believe in their dreams through education.')
    story = models.TextField(blank=True)
    learners_reached = models.PositiveIntegerField(default=0)
    schools_reached = models.PositiveIntegerField(default=0)
    contact_phone = models.CharField(max_length=20, blank=True)
    # a separate mobile-money account for the fund (falls back to the printing numbers when empty)
    mtn_phone = models.CharField(max_length=20, blank=True)
    mtn_name = models.CharField(max_length=100, blank=True)
    airtel_phone = models.CharField(max_length=20, blank=True)
    airtel_name = models.CharField(max_length=100, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def load(cls):
        obj = cls.objects.first()
        return obj or cls.objects.create()


class CareSchool(models.Model):
    name = models.CharField(max_length=120)
    place = models.CharField(max_length=120, blank=True)
    pupils = models.PositiveIntegerField(default=0)
    needs = models.CharField(max_length=300, blank=True)
    goal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']


class CareDonation(models.Model):
    SOURCES = [('donate', 'Donation'), ('roundup', 'Round up'), ('sponsor', 'Sponsor a school')]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    school = models.ForeignKey(CareSchool, null=True, blank=True, on_delete=models.SET_NULL, related_name='donations')
    name = models.CharField(max_length=80, blank=True)
    anonymous = models.BooleanField(default=False)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    source = models.CharField(max_length=10, default='donate')
    method = models.CharField(max_length=10)                     # mtn, airtel, wallet, cash
    phone = models.CharField(max_length=20, blank=True)
    transaction_id = models.CharField(max_length=100, blank=True)
    transaction_message = models.TextField(blank=True)
    order_id = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=10, default='pending', db_index=True)   # pending, confirmed, rejected
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']


class CareSpend(models.Model):
    """Money spent for the children. Every row should point at a receipt so donors can check it."""
    CATEGORIES = [('books', 'Books and reading'), ('prizes', 'Prizes'), ('printing', 'Printing'), ('transport', 'Transport'),
                  ('food', 'Food and drinks'), ('equipment', 'Equipment'), ('other', 'Other')]
    spent_on = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    category = models.CharField(max_length=12, default='other')
    description = models.CharField(max_length=200)
    school = models.ForeignKey(CareSchool, null=True, blank=True, on_delete=models.SET_NULL, related_name='spends')
    receipt = models.CharField(max_length=200, blank=True)       # receipt number or a link to a photo
    receipt_photo = models.TextField(blank=True)                 # small JPEG as a data URL, kept in the database
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-spent_on', '-id']


class CareVolunteer(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    name = models.CharField(max_length=80)
    phone = models.CharField(max_length=20)
    email = models.CharField(max_length=120, blank=True)
    message = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, default='new')      # new, contacted, active, declined
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class CareUpdate(models.Model):
    """A story on the impact timeline: what we did, where, with a photo if the school and parents agreed."""
    title = models.CharField(max_length=120)
    body = models.TextField(blank=True)
    happened_on = models.DateField()
    school = models.ForeignKey(CareSchool, null=True, blank=True, on_delete=models.SET_NULL, related_name='updates')
    photo = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-happened_on', '-id']


class ClientError(models.Model):
    """A crash or failed request seen in someone's browser. Same problem on the same page is one row with a count."""
    fingerprint = models.CharField(max_length=40, unique=True)
    kind = models.CharField(max_length=12, default='crash')      # crash, promise, api
    message = models.CharField(max_length=300)
    stack = models.TextField(blank=True)
    page = models.CharField(max_length=200, blank=True)          # where in the app it happened
    source = models.CharField(max_length=200, blank=True)        # file and line, or the API path
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    device = models.CharField(max_length=200, blank=True)
    build = models.CharField(max_length=40, blank=True)
    count = models.PositiveIntegerField(default=1)
    resolved = models.BooleanField(default=False)
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['resolved', '-last_seen']


class ExpoPushToken(models.Model):
    """A phone running the native app, so notifications can reach it even when the app is closed."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='expo_tokens')
    token = models.CharField(max_length=200, unique=True)
    platform = models.CharField(max_length=12, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class TelegramLink(models.Model):
    """A staff member's private Telegram chat with the PrintHub bot."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='telegram_link')
    chat_id = models.BigIntegerField()
    tg_user_id = models.BigIntegerField(db_index=True)
    tg_username = models.CharField(max_length=64, blank=True)
    muted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)


class TelegramChat(models.Model):
    """A Telegram group that receives alerts: one per station, or one for all admins."""
    chat_id = models.BigIntegerField(unique=True)
    kind = models.CharField(max_length=10)                       # station, admin
    station = models.ForeignKey('stations.Station', null=True, blank=True, on_delete=models.CASCADE, related_name='+')
    title = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class TelegramCode(models.Model):
    """A short one-time code that proves who is linking a chat. Valid for 15 minutes."""
    code = models.CharField(max_length=16, unique=True)
    kind = models.CharField(max_length=10)                       # user, station, admin
    ref_id = models.PositiveIntegerField(null=True, blank=True)  # user id or station id
    expires_at = models.DateTimeField()


class TelegramNote(models.Model):
    """Remembers an automatic Telegram message already sent (a late-order warning, the daily summary), so it never repeats."""
    key = models.CharField(max_length=80, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class TelegramDraft(models.Model):
    """A client's half-finished order in the bot: the file they sent and the options chosen so far."""
    chat_id = models.BigIntegerField(unique=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)


class MomoRequest(models.Model):
    """One "approve this payment" prompt sent to a customer's MTN phone."""
    ref = models.CharField(max_length=36, unique=True)
    order = models.ForeignKey('orders.Order', on_delete=models.CASCADE, related_name='+')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    phone = models.CharField(max_length=20)
    status = models.CharField(max_length=12, default='pending', db_index=True)      # pending, successful, failed
    reason = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

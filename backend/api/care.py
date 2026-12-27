"""PrintHub Cares helpers: money in, money out, and the round-up used at checkout."""
from decimal import Decimal

from django.db.models import Sum

from . import wallet
from .models import CareDonation, CareSpend

ROUNDUP_MIN, ROUNDUP_MAX = Decimal('100'), Decimal('10000')


def raised():
    return CareDonation.objects.filter(status='confirmed').aggregate(t=Sum('amount'))['t'] or Decimal('0')


def spent():
    return CareSpend.objects.aggregate(t=Sum('amount'))['t'] or Decimal('0')


def take_roundup(user, order, amount):
    """Move `amount` from the client's wallet to the fund. Returns the amount taken (0 if not allowed).
    Called inside the wallet-payment transaction, after the order itself has been paid."""
    try:
        amount = Decimal(str(amount or 0))
    except Exception:
        return Decimal('0')
    if amount < ROUNDUP_MIN or amount > ROUNDUP_MAX or wallet.balance(user) < amount:
        return Decimal('0')
    wallet.credit(user, -amount, 'care', f'order-{order.id}', 'Round up for children')
    CareDonation.objects.create(user=user, name=user.first_name or user.username, amount=amount, source='roundup',
                                method='wallet', order_id=order.id, status='confirmed')
    return amount


def thank(don):
    """Thank a signed-in giver. The notification also goes out on WhatsApp for people who switched that on."""
    if not don.user_id:
        return
    try:
        from notifications.models import Notification
        where = f' for {don.school.name}' if don.school_id else ''
        Notification.create_notification(
            user=don.user, notification_type='care_thanks', title='Thank you for your gift',
            message=f'Your gift of UGX {int(don.amount):,}{where} is in the PrintHub Cares fund. '
                    f'Receipt number CARE-{don.id}. You are helping children in Kabale learn.', link='/cares')
    except Exception:
        pass


def referral_pledge(payment):
    """When a referred friend's first order is paid, PrintHub pledges a small gift to the fund in the referrer's name.
    It stays 'pledged' (not counted as raised) until the admin records that PrintHub paid it in."""
    from django.conf import settings
    try:
        from referrals.models import Referral
        amount = Decimal(str(getattr(settings, 'CARE_REFERRAL_PLEDGE', 200)))
        if amount <= 0:
            return
        ref = Referral.objects.filter(referee=payment.user).select_related('referrer').first()
        if not ref:
            return
        if CareDonation.objects.filter(source='referral', order_id=payment.order_id).exists():
            return
        from payments.models import Payment
        if Payment.objects.filter(user=payment.user, status='approved').exclude(pk=payment.pk).exists():
            return   # only the first paid order counts
        who = ref.referrer
        don = CareDonation.objects.create(user=who, name=who.first_name or who.username, amount=amount, source='referral',
                                          method='printhub', order_id=payment.order_id, status='pledged',
                                          note=f'{payment.user.username} printed their first order')
        from notifications.models import Notification
        Notification.create_notification(
            user=who, notification_type='care_thanks', title='Your invite helped a child',
            message=f'{payment.user.username} paid for their first print, so PrintHub is giving UGX {int(amount):,} '
                    f'to the children in your name.', link='/cares')
        return don
    except Exception:
        return

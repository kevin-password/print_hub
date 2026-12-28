"""Clears test data so the site starts fresh. KEEPS: your settings (stations, payment numbers, prices, discount codes,
delivery zones, announcements, Cares settings and schools) and the admin and agent accounts. Wipes: clients, orders,
payments, wallets, notifications, Cares gifts, logs, referrals, queues.

On Render (free plan, no shell): add the environment variable RESET_TEST_DATA with any new value, such as wipe-2026-12-28,
and redeploy. It wipes once for that value and records it, so leaving the variable set never wipes again.
Add RESET_TEST_DATA_ALL_USERS=1 as well to delete every account (then create a new admin).
Locally:  python manage.py reset_test_data --token mytoken          (shows what would go)
          python manage.py reset_test_data --token mytoken --yes    (does it)"""
import os

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError

KEEP = {
    'accounts.customuser', 'stations.station', 'finances.merchantsettings', 'finances.commissionrate', 'finances.discountcode',
    'finances.paperinventory', 'orders.systemsettings', 'orders.announcement', 'orders.supportsettings', 'orders.deliveryzone',
    'api.caresettings', 'api.careschool', 'api.telegramlink', 'api.telegramchat', 'api.telegramnote', 'api.emailquota',
}
SKIP_APPS = {'auth', 'contenttypes', 'sessions', 'admin', 'authtoken', 'sites', 'staticfiles', 'messages'}


class Command(BaseCommand):
    help = 'Wipe test data (orders, payments, clients, logs) and keep settings and staff. Safe to repeat.'

    def add_arguments(self, parser):
        parser.add_argument('--token', help='A name for this wipe. The same token never wipes twice.')
        parser.add_argument('--from-env', action='store_true', help='Read RESET_TEST_DATA from the environment (used by the Render build).')
        parser.add_argument('--yes', action='store_true', help='Actually delete. Without it, only shows what would go.')
        parser.add_argument('--all-users', action='store_true', help='Also delete admin and agent accounts.')

    def handle(self, *args, **o):
        from api.models import TelegramNote
        token, yes, all_users = o['token'], o['yes'], o['all_users']
        if o['from_env']:
            token = os.environ.get('RESET_TEST_DATA', '').strip()
            if not token:
                return
            yes = True
            all_users = os.environ.get('RESET_TEST_DATA_ALL_USERS', '') == '1'
        if not token:
            raise CommandError('Give a --token, any name for this wipe, for example --token fresh-start.')
        key = f'wipe:{token}'[:80]
        if TelegramNote.objects.filter(key=key).exists():
            self.stdout.write(f'Already wiped for token "{token}". Nothing to do. (Use a new value to wipe again.)')
            return
        User = get_user_model()
        staff = Q(is_superuser=True) | Q(is_staff=True) | Q(role__in=('admin', 'agent'))
        doomed_users = User.objects.all() if all_users else User.objects.exclude(staff)
        plan = [(m, m.objects.count()) for m in apps.get_models()
                if m._meta.app_label not in SKIP_APPS and m._meta.label_lower not in KEEP and m.objects.exists()]
        self.stdout.write(f'Users to delete: {doomed_users.count()} of {User.objects.count()}' + (' (ALL accounts)' if all_users else ' (admins and agents are kept)'))
        for m, n in plan:
            self.stdout.write(f'  {m._meta.label}: {n}')
        if not yes:
            self.stdout.write('Nothing deleted. Add --yes to do it.')
            return
        with transaction.atomic():
            todo = [m for m, _ in plan]
            for _ in range(6):                                  # a few passes so parent/child order never matters
                left = []
                for m in todo:
                    try:
                        with transaction.atomic():
                            m.objects.all().delete()
                    except (ProtectedError, IntegrityError):
                        left.append(m)
                todo = left
                if not todo:
                    break
            if todo:
                raise CommandError('Could not clear: ' + ', '.join(m._meta.label for m in todo))
            doomed_users.delete()
            TelegramNote.objects.create(key=key)
        self.stdout.write(f'Done. Fresh start recorded as "{token}".')

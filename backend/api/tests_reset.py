"""Tests for the fresh-start command."""
import os
from io import StringIO
from unittest import mock

from django.core.management import call_command

from .tests import BaseCase


class ResetTests(BaseCase):
    def run_cmd(self, *args, env=None):
        out = StringIO()
        with mock.patch.dict(os.environ, env or {}):
            call_command('reset_test_data', *args, stdout=out)
        return out.getvalue()

    def test_dry_run_deletes_nothing(self):
        from orders.models import Order
        self.make_order()
        self.assertIn('Nothing deleted', self.run_cmd('--token', 't0'))
        self.assertEqual(Order.objects.count(), 1)

    def test_wipes_clients_and_data_but_keeps_staff_and_settings(self):
        from django.contrib.auth import get_user_model
        from notifications.models import Notification
        from orders.models import Order
        from stations.models import Station
        self.make_order()
        Notification.create_notification(user=self.client_user, notification_type='order_status', title='t', message='m')
        self.run_cmd('--token', 't1', '--yes')
        User = get_user_model()
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(Notification.objects.count(), 0)
        self.assertFalse(User.objects.filter(pk=self.client_user.pk).exists())
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())
        self.assertTrue(User.objects.filter(pk=self.agent.pk).exists())
        self.assertTrue(Station.objects.filter(pk=self.station.pk).exists())

    def test_same_token_never_wipes_twice_and_env_mode_needs_the_variable(self):
        from orders.models import Order
        self.run_cmd('--from-env', env={'RESET_TEST_DATA': ''})                       # not set: does nothing
        self.make_order()
        self.assertEqual(Order.objects.count(), 1)
        self.run_cmd('--from-env', env={'RESET_TEST_DATA': 'wipe-1'})
        self.assertEqual(Order.objects.count(), 0)
        self.make_order(user=self.admin)
        self.assertIn('Already wiped', self.run_cmd('--from-env', env={'RESET_TEST_DATA': 'wipe-1'}))
        self.assertEqual(Order.objects.count(), 1)                                      # left set on Render: no second wipe

    def test_all_users_flag_removes_staff_too(self):
        from django.contrib.auth import get_user_model
        self.run_cmd('--token', 't2', '--yes', '--all-users')
        self.assertEqual(get_user_model().objects.count(), 0)

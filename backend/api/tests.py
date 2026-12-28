"""API tests. Run with:  python manage.py test api"""
import json
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from finances.models import MerchantSettings
from orders.models import Order
from payments.models import Payment
from stations.models import Station

User = get_user_model()
MEDIA = tempfile.mkdtemp()


@override_settings(SECURE_SSL_REDIRECT=False, RATELIMIT_ENABLE=False, MEDIA_ROOT=MEDIA,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class BaseCase(APITestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.station = Station.objects.create(name='Test Station')
        self.other_station = Station.objects.create(name='Other Station')
        self.client_user = User.objects.create_user('alice', 'alice@example.com', 'secret-pass-1', role='client')
        self.admin = User.objects.create_user('boss', 'boss@example.com', 'secret-pass-1', role='admin')
        self.agent = User.objects.create_user('agent1', 'agent@example.com', 'secret-pass-1', role='agent',
                                              station=self.station)
        MerchantSettings.objects.create(payment_method='mtn', merchant_name='PrintHub', merchant_phone='0771234567')

    def as_user(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def make_order(self, user=None, **kw):
        defaults = dict(client=user or self.client_user, station=self.station, file_name='x.pdf', page_count=10,
                        total_price=2000, file=SimpleUploadedFile('x.pdf', b'%PDF-1.4'))
        defaults.update(kw)
        return Order.objects.create(**defaults)


class PricingTests(BaseCase):
    def quote(self, **body):
        r = self.client.post('/api/v1/pricing/quote/', body, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_black_and_white(self):
        self.assertEqual(self.quote(page_count=10)['total'], 2000)

    def test_colour_double_sided_spiral(self):
        q = self.quote(page_count=10, is_color=True, is_double_sided=True, binding='spiral')
        self.assertEqual(q['total'], 300 * 5 + 1000)

    def test_copies_multiply(self):
        self.assertEqual(self.quote(page_count=4, copies=3)['total'], 200 * 4 * 3)

    def test_passport_forces_rules(self):
        q = self.quote(order_type='passport', copies=2, binding='spiral', is_double_sided=True)
        self.assertEqual(q['options']['copies'], 6)
        self.assertEqual(q['total'], 6000)
        self.assertTrue(q['options']['is_color'])
        self.assertEqual(q['options']['binding'], 'none')

    def test_scanned(self):
        self.assertEqual(self.quote(order_type='scanned', page_count=5, is_color=True)['total'], 300 * 5)

    def test_legacy_discount_code(self):
        q = self.quote(page_count=10, discount_code='STUDENT20')
        self.assertEqual(q['total'], 1600)


class AuthTests(BaseCase):
    def test_register_login_me(self):
        r = self.client.post('/api/v1/auth/register/', {'username': 'bob', 'email': 'bob@example.com',
                                                          'password': 'long-enough-pw'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['user']['role'], 'client')
        r = self.client.post('/api/v1/auth/login/', {'username': 'bob', 'password': 'long-enough-pw'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + r.json()['token'])
        self.assertEqual(self.client.get('/api/v1/auth/me/').json()['username'], 'bob')

    def test_duplicate_username_and_bad_login(self):
        r = self.client.post('/api/v1/auth/register/', {'username': 'alice', 'email': 'n@example.com',
                                                          'password': 'long-enough-pw'}, format='json')
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/v1/auth/login/', {'username': 'alice', 'password': 'nope'}, format='json')
        self.assertEqual(r.status_code, 401)

    def test_registration_cannot_choose_role(self):
        self.client.post('/api/v1/auth/register/', {'username': 'eve', 'email': 'e@example.com',
                                                      'password': 'long-enough-pw', 'role': 'admin'}, format='json')
        self.assertEqual(User.objects.get(username='eve').role, 'client')

    def test_login_with_email(self):
        r = self.client.post('/api/v1/auth/login/', {'username': 'alice@example.com', 'password': 'secret-pass-1'}, format='json')
        self.assertEqual(r.status_code, 200)

    def test_referral_bonus_on_signup(self):
        from referrals.models import ReferralBonus, ReferralCode
        code = ReferralCode.get_or_create_for_user(self.client_user).code
        r = self.client.post('/api/v1/auth/register/', {'username': 'ref1', 'email': 'r@example.com',
                                                          'password': 'long-enough-pw', 'referral_code': code}, format='json')
        self.assertTrue(r.json()['referral_applied'])
        self.assertEqual(ReferralBonus.objects.filter(user=self.client_user).count(), 1)
        self.assertEqual(ReferralBonus.objects.filter(user__username='ref1').count(), 1)


class OrderTests(BaseCase):
    def upload(self, name='doc.txt', **extra):
        data = {'files': SimpleUploadedFile(name, b'hello world'), 'page_count': 10, 'station': self.station.id}
        data.update(extra)
        return self.client.post('/api/v1/orders/', data, format='multipart')

    def test_requires_login(self):
        self.assertEqual(self.client.get('/api/v1/orders/').status_code, 401)

    def test_create_prices_on_server(self):
        self.as_user(self.client_user)
        r = self.upload(is_color='true', calculated_price='1')   # a tampered client price must be ignored
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['orders'][0]['total_price'], 3000)

    def test_rejects_bad_extension(self):
        self.as_user(self.client_user)
        self.assertEqual(self.upload('virus.exe').status_code, 400)

    def test_passport_capture_data_url(self):
        self.as_user(self.client_user)
        png = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAH33DbAAAAABJRU5ErkJggg=='
        r = self.client.post('/api/v1/orders/', {'passport_data': png, 'copies': 2, 'station': self.station.id}, format='multipart')
        self.assertEqual(r.status_code, 201, r.content)
        o = r.json()['orders'][0]
        self.assertEqual((o['order_type'], o['copies'], o['total_price']), ('passport', 6, 6000))

    def test_multi_file_splits_pages_and_charges_delivery_once(self):
        from orders.models import DeliveryZone
        zone = DeliveryZone.objects.create(name='Town', delivery_fee=1500)
        self.as_user(self.client_user)
        files = [SimpleUploadedFile('a.txt', b'a'), SimpleUploadedFile('b.txt', b'b')]
        r = self.client.post('/api/v1/orders/', {'files': files, 'page_count': 10, 'delivery_type': 'delivery',
                                                  'delivery_zone': zone.id, 'station': self.station.id}, format='multipart')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['count'], 2)
        # With several files the server counts pages itself (billable_pages) and ignores the client's
        # page_count. Each tiny .txt is 1 page: 2 pages x 200 + 1500 delivery, charged once.
        self.assertEqual(r.json()['total'], 2 * 200 + 1500)

    def test_cancel_rules(self):
        o = self.make_order()
        self.as_user(self.agent)
        self.assertEqual(self.client.post(f'/api/v1/orders/{o.id}/cancel/', {}, format='json').status_code, 403)
        self.as_user(self.client_user)
        self.assertEqual(self.client.post(f'/api/v1/orders/{o.id}/cancel/', {'reason': 'oops'}, format='json').status_code, 200)
        o.refresh_from_db()
        self.assertEqual(o.status, 'cancelled')
        self.assertEqual(self.client.post(f'/api/v1/orders/{o.id}/cancel/', {}, format='json').status_code, 400)

    def test_other_users_order_hidden(self):
        o = self.make_order(user=self.admin)
        self.as_user(self.client_user)
        self.assertEqual(self.client.get(f'/api/v1/orders/{o.id}/').status_code, 403)

    def test_track_hides_personal_data(self):
        o = self.make_order()
        r = self.client.get(f'/api/v1/track/?order_id={o.id}')
        self.assertEqual(r.status_code, 200)
        body = r.content.decode()
        self.assertNotIn('alice', body)
        self.assertNotIn('x.pdf', body)


class StaffTests(BaseCase):
    def test_agent_limited_to_own_station(self):
        mine = self.make_order()
        theirs = self.make_order(station=self.other_station)
        self.as_user(self.agent)
        ids = [o['id'] for o in self.client.get('/api/v1/staff/orders/').json()['results']]
        self.assertEqual(ids, [mine.id])
        r = self.client.post(f'/api/v1/staff/orders/{theirs.id}/action/', {'action': 'update_status', 'status': 'paid'}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_status_change_sets_timestamps(self):
        o = self.make_order()
        self.as_user(self.agent)
        r = self.client.post(f'/api/v1/staff/orders/{o.id}/action/', {'action': 'update_status', 'status': 'paid'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        o.refresh_from_db()
        self.assertEqual(o.status, 'paid')
        self.assertIsNotNone(o.paid_at)

    def test_postpone_bounds(self):
        o = self.make_order()
        self.as_user(self.agent)
        url = f'/api/v1/staff/orders/{o.id}/action/'
        self.assertEqual(self.client.post(url, {'action': 'postpone_order', 'extra_minutes': 5000}, format='json').status_code, 400)
        self.assertEqual(self.client.post(url, {'action': 'postpone_order', 'extra_minutes': 45}, format='json').status_code, 200)
        o.refresh_from_db()
        self.assertEqual(o.postponed_minutes, 45)

    def test_client_cannot_use_staff_endpoints(self):
        self.as_user(self.client_user)
        self.assertEqual(self.client.get('/api/v1/staff/orders/').status_code, 403)
        self.assertEqual(self.client.get('/api/v1/finance/dashboard/').status_code, 403)

    def test_pause_and_resume(self):
        self.as_user(self.admin)
        self.assertTrue(self.client.post('/api/v1/staff/system/', {'action': 'pause', 'reason': 'power'}, format='json').json()['is_paused'])
        self.assertFalse(self.client.post('/api/v1/staff/system/', {'action': 'resume'}, format='json').json()['is_paused'])

    def test_bulk_status_only_allowed_values(self):
        o = self.make_order()
        self.as_user(self.admin)
        self.assertEqual(self.client.post('/api/v1/staff/orders/bulk-status/', {'status': 'pending', 'order_ids': [o.id]}, format='json').status_code, 400)
        r = self.client.post('/api/v1/staff/orders/bulk-status/', {'status': 'printing', 'order_ids': [o.id]}, format='json')
        self.assertEqual(r.json()['updated'], 1)


class PaymentTests(BaseCase):
    def pay(self, order, tx='NP123456789'):
        return self.client.post(f'/api/v1/orders/{order.id}/pay/', {
            'payment_method': 'mtn', 'customer_phone': '0771111111', 'transaction_id': tx,
            'transaction_message': 'You have sent UGX 2,000 ... Transaction ID ' + tx}, format='json')

    def test_full_payment_flow(self):
        o = self.make_order()
        self.as_user(self.client_user)
        r = self.pay(o)
        self.assertEqual(r.status_code, 201, r.content)
        p = Payment.objects.get()
        self.assertEqual(p.customer_phone, '+256771111111')
        self.assertEqual(self.pay(o, 'NP999999999').status_code, 409)   # one pending payment per order

        self.as_user(self.admin)
        r = self.client.post(f'/api/v1/staff/payments/{p.id}/action/', {'action': 'approve'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        o.refresh_from_db()
        self.assertEqual(o.status, 'paid')
        self.assertIsNotNone(o.paid_at)

    def test_duplicate_transaction_id_rejected(self):
        a, b = self.make_order(), self.make_order()
        self.as_user(self.client_user)
        self.assertEqual(self.pay(a).status_code, 201)
        self.assertEqual(self.pay(b).status_code, 400)

    def test_reject_requires_reason_and_resubmit(self):
        o = self.make_order()
        self.as_user(self.client_user)
        self.pay(o)
        p = Payment.objects.get()
        self.as_user(self.admin)
        url = f'/api/v1/staff/payments/{p.id}/action/'
        self.assertEqual(self.client.post(url, {'action': 'reject'}, format='json').status_code, 400)
        self.assertEqual(self.client.post(url, {'action': 'reject', 'reason': 'No such txn'}, format='json').status_code, 200)
        self.as_user(self.client_user)
        r = self.client.post(f'/api/v1/payments/{p.id}/resubmit/', {'transaction_id': 'NP555555555'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)

    def test_agent_cannot_approve(self):
        o = self.make_order()
        self.as_user(self.client_user)
        self.pay(o)
        self.as_user(self.agent)
        r = self.client.post(f"/api/v1/staff/payments/{Payment.objects.get().id}/action/", {'action': 'approve'}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_extract_transaction(self):
        self.as_user(self.client_user)
        r = self.client.post('/api/v1/payments/extract-transaction/', {
            'message': 'You have sent UGX 2,000 to PrintHub. Transaction ID: NP12345678', 'payment_method': 'mtn'}, format='json')
        body = r.json()
        self.assertEqual(body['transaction_id'], 'NP12345678')
        self.assertEqual(body['amount'], 2000.0)


class FinanceTests(BaseCase):
    def test_commission_single_active_and_validation(self):
        self.as_user(self.admin)
        self.assertEqual(self.client.post('/api/v1/finance/commission-rates/', {'rate_percentage': 120}, format='json').status_code, 400)
        self.client.post('/api/v1/finance/commission-rates/', {'rate_percentage': 10}, format='json')
        self.client.post('/api/v1/finance/commission-rates/', {'rate_percentage': 15}, format='json')
        from finances.models import CommissionRate
        self.assertEqual(CommissionRate.objects.filter(is_active=True).count(), 1)

    def test_expense_creates_financial_record(self):
        self.as_user(self.admin)
        r = self.client.post('/api/v1/finance/expenses/', {'category': 'toner', 'amount': '25000', 'description': 'Toner'}, format='multipart')
        self.assertEqual(r.status_code, 201, r.content)
        from finances.models import FinancialRecord
        self.assertTrue(FinancialRecord.objects.filter(transaction_type='expense', amount=25000).exists())

    def test_dashboard_shape(self):
        self.as_user(self.admin)
        r = self.client.get('/api/v1/finance/dashboard/?date=week')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(r.json()['revenue_trend']), 30)

    def test_restock(self):
        from finances.models import PaperInventory
        p = PaperInventory.objects.create(paper_type='A4_white', quantity=10, cost_per_sheet=30)
        self.as_user(self.admin)
        r = self.client.post('/api/v1/finance/paper/', {'action': 'restock', 'inventory_id': p.id, 'quantity': 500}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        p.refresh_from_db()
        self.assertEqual(p.quantity, 510)


class NotificationTests(BaseCase):
    def test_notifications_are_private(self):
        from notifications.models import Notification
        n = Notification.create_notification(self.admin, 'order_status', 't', 'm')
        self.as_user(self.client_user)
        self.client.post(f'/api/v1/notifications/{n.id}/read/')
        n.refresh_from_db()
        self.assertFalse(n.is_read)


class PickupTests(BaseCase):
    def _ready(self, **kw):
        o = self.make_order(**kw)
        Order.objects.filter(pk=o.pk).update(status='ready')
        return o

    def test_owner_sees_code_others_do_not(self):
        o = self._ready()
        self.as_user(self.client_user)
        d = self.client.get(f'/api/v1/orders/{o.id}/').json()
        self.assertEqual(len(d['pickup_code']), 6)
        self.assertEqual(d['pickup_qr'], f"PH1:{o.id}:{d['pickup_code']}")
        self.as_user(self.admin)
        self.assertNotIn('pickup_code', self.client.get(f'/api/v1/orders/{o.id}/').json())

    def test_verify_and_collect(self):
        o = self._ready()
        self.as_user(self.client_user)
        code = self.client.get(f'/api/v1/orders/{o.id}/').json()['pickup_code']
        self.as_user(self.agent)
        url = '/api/v1/staff/orders/verify-pickup/'
        r = self.client.post(url, {'order_id': o.id, 'code': code.lower()}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()['can_collect'])
        o.refresh_from_db()
        self.assertEqual(o.status, 'ready')
        r = self.client.post(url, {'qr': f'PH1:{o.id}:{code}', 'collect': True}, format='json')
        self.assertTrue(r.json()['collected'])
        o.refresh_from_db()
        self.assertEqual(o.status, 'collected')

    def test_wrong_code_and_wrong_station(self):
        o = self._ready()
        self.as_user(self.agent)
        r = self.client.post('/api/v1/staff/orders/verify-pickup/', {'order_id': o.id, 'code': 'AAAAAA'}, format='json')
        self.assertEqual(r.status_code, 404)
        far = self._ready(station=self.other_station)
        self.as_user(self.client_user)
        code = self.client.get(f'/api/v1/orders/{far.id}/').json()['pickup_code']
        self.as_user(self.agent)
        r = self.client.post('/api/v1/staff/orders/verify-pickup/', {'order_id': far.id, 'code': code}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_clients_cannot_verify(self):
        o = self._ready()
        self.as_user(self.client_user)
        r = self.client.post('/api/v1/staff/orders/verify-pickup/', {'order_id': o.id, 'code': 'x'}, format='json')
        self.assertEqual(r.status_code, 403)


class PushTests(BaseCase):
    def test_route_for_translates_legacy_links(self):
        from .push import route_for
        self.assertEqual(route_for('/orders/7/receipt/'), '/orders/7')
        self.assertEqual(route_for('/payments/order/7/'), '/orders/7/pay')
        self.assertEqual(route_for(''), '/notifications')

    def test_creating_a_notification_without_keys_is_safe(self):
        from notifications.models import Notification
        n = Notification.create_notification(self.client_user, 'order_ready', 'Ready', 'Your order is ready', '/orders/1/receipt/')
        self.assertTrue(n.pk)


class ReorderTests(BaseCase):
    def test_reorder_copies_file_and_reprices(self):
        src = self.make_order(copies=2)
        self.as_user(self.client_user)
        r = self.client.post(f'/api/v1/orders/{src.id}/reorder/', {'copies': 3}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        new = Order.objects.get(pk=r.json()['order']['id'])
        self.assertNotEqual(new.pk, src.pk)
        self.assertEqual(new.status, 'pending')
        self.assertEqual(new.copies, 3)
        self.assertEqual(new.client, self.client_user)
        self.assertTrue(new.file)
        self.assertGreater(new.total_price, 0)

    def test_cannot_reorder_someone_elses_order(self):
        src = self.make_order()
        self.as_user(self.admin)
        r = self.client.post(f'/api/v1/orders/{src.id}/reorder/', {}, format='json')
        self.assertEqual(r.status_code, 404)


class WhatsAppTests(BaseCase):
    def test_phone_normalising(self):
        from .whatsapp import normalize_phone
        self.assertEqual(normalize_phone('0771234567'), '256771234567')
        self.assertEqual(normalize_phone('+256 771 234 567'), '256771234567')
        self.assertEqual(normalize_phone('771234567'), '256771234567')
        self.assertEqual(normalize_phone('abc'), '')

    def test_opt_in_needs_phone(self):
        self.as_user(self.client_user)
        r = self.client.post('/api/v1/notifications/whatsapp/', {'enabled': True}, format='json')
        self.assertEqual(r.status_code, 400)
        self.client_user.phone_number = '0771234567'
        self.client_user.save()
        r = self.client.post('/api/v1/notifications/whatsapp/', {'enabled': True}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()['enabled'])
        self.assertEqual(r.json()['phone'], '+256771234567')

    def test_test_message_reports_unconfigured(self):
        self.client_user.phone_number = '0771234567'
        self.client_user.save()
        self.as_user(self.client_user)
        r = self.client.post('/api/v1/notifications/whatsapp/', {'test': True}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_send_uses_cloud_api(self):
        from unittest import mock
        from django.test import override_settings
        from .whatsapp import send_whatsapp
        with override_settings(WHATSAPP_API_TOKEN='t', WHATSAPP_PHONE_NUMBER_ID='123', WHATSAPP_TEMPLATE_NAME=''):
            with mock.patch('api.whatsapp.requests.post') as post:
                post.return_value.status_code = 200
                ok, _ = send_whatsapp('0771234567', 'hello')
        self.assertTrue(ok)
        sent = post.call_args.kwargs['json']
        self.assertEqual(sent['to'], '256771234567')
        self.assertEqual(sent['text']['body'], 'hello')


    def test_gateway_mode(self):
        from unittest import mock
        from django.test import override_settings
        from .whatsapp import configured, send_whatsapp
        with override_settings(WHATSAPP_API_TOKEN='', WHATSAPP_PHONE_NUMBER_ID='', WHATSAPP_GATEWAY_URL='http://127.0.0.1:3001', WHATSAPP_GATEWAY_KEY='k'):
            self.assertTrue(configured())
            with mock.patch('api.whatsapp.requests.post') as post:
                post.return_value.status_code = 200
                ok, _ = send_whatsapp('0771234567', 'hi')
        self.assertTrue(ok)
        self.assertEqual(post.call_args.args[0], 'http://127.0.0.1:3001/send')
        self.assertEqual(post.call_args.kwargs['json'], {'to': '256771234567', 'text': 'hi'})
        self.assertEqual(post.call_args.kwargs['headers'], {'X-API-Key': 'k'})


class Batch1Tests(BaseCase):
    def test_audit_trail_records_staff_actions(self):
        from .models import AuditLog
        o = self.make_order()
        self.as_user(self.agent)
        self.client.post(f'/api/v1/staff/orders/{o.id}/action/', {'action': 'update_status', 'status': 'paid'}, format='json')
        self.assertTrue(AuditLog.objects.filter(action='order.update_status', actor=self.agent).exists())
        r = self.client.get('/api/v1/staff/audit/')
        self.assertEqual(r.status_code, 403)
        self.as_user(self.admin)
        r = self.client.get('/api/v1/staff/audit/')
        self.assertEqual(r.status_code, 200)
        self.assertGreaterEqual(r.json()['count'], 1)

    def test_loyalty_reward_every_tenth_collected_order(self):
        from .services import loyalty_status
        def collected():
            o = self.make_order()
            Order.objects.filter(pk=o.pk).update(status='collected')
        for _ in range(9):
            collected()
        self.assertEqual(loyalty_status(self.client_user)['available'], 0)
        collected()
        self.assertEqual(loyalty_status(self.client_user)['available'], 1)
        self.as_user(self.client_user)
        r = self.client.post('/api/v1/orders/', {'file': SimpleUploadedFile('a.txt', b'hello world, this is text'), 'page_count': 10,
                                                  'station': self.station.id, 'use_loyalty_reward': 'true'}, format='multipart')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(loyalty_status(self.client_user)['available'], 0)
        from .models import LoyaltyRedemption
        self.assertEqual(LoyaltyRedemption.objects.count(), 1)

    def test_class_link_flow(self):
        src = self.make_order()
        self.as_user(self.client_user)
        r = self.client.post(f'/api/v1/orders/{src.id}/share/', {'title': 'Maths notes'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        code = r.json()['code']
        self.client.credentials()  # public view
        r = self.client.get(f'/api/v1/class/{code}/')
        self.assertEqual(r.status_code, 200)
        self.assertGreater(r.json()['price_per_copy'], 0)
        self.as_user(self.admin)
        r = self.client.post(f'/api/v1/class/{code}/order/', {'copies': 2}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        new = Order.objects.get(pk=r.json()['order']['id'])
        self.assertEqual(new.client, self.admin)
        self.assertEqual(new.copies, 2)
        self.as_user(self.client_user)
        self.client.post(f'/api/v1/class/{code}/close/')
        self.client.credentials()
        self.assertEqual(self.client.get(f'/api/v1/class/{code}/').status_code, 404)

    def test_promotion_creates_code_and_announcement(self):
        from finances.models import DiscountCode
        from orders.models import Announcement
        self.as_user(self.admin)
        r = self.client.post('/api/v1/finance/promotions/', {'title': 'Exam week', 'code': 'exam20', 'percent': 20, 'days': 5}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(DiscountCode.objects.filter(code='EXAM20').exists())
        self.assertIn('EXAM20', Announcement.get_active().message)

    def test_cashup_shape_and_agent_scope(self):
        self.as_user(self.agent)
        r = self.client.get('/api/v1/finance/cashup/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['station_id'], self.station.id)
        self.assertIn('payments_in', r.json())

    def test_sms_check_verdicts(self):
        from payments.models import Payment
        from .utils import sms_check
        o = self.make_order(total_price=2000)
        p = Payment(order=o, user=self.client_user, amount=2000, payment_method='mtn', transaction_id='NP123456',
                    transaction_message='You have paid UGX 2,000 to PrintHub. Transaction ID: NP123456', merchant_name='PrintHub',
                    merchant_phone='0771234567')
        self.assertEqual(sms_check(p)['verdict'], 'match')
        p.transaction_message = 'You have paid UGX 500 to PrintHub. Transaction ID: NP123456'
        self.assertEqual(sms_check(p)['verdict'], 'mismatch')
        p.transaction_message = 'Payment received ref NP123456'
        self.assertEqual(sms_check(p)['verdict'], 'unclear')


class FileCheckTests(APITestCase):
    def test_blank_and_small_image_warn(self):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from api.filecheck import file_warnings
        buf = io.BytesIO()
        Image.new('RGB', (200, 200), 'white').save(buf, 'PNG')
        up = SimpleUploadedFile('tiny.png', buf.getvalue(), content_type='image/png')
        w = file_warnings(up)
        self.assertTrue(any('small' in x for x in w))
        self.assertEqual(up.read(1), buf.getvalue()[:1])  # pointer reset

    def test_garbage_pdf_never_raises(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from api.filecheck import file_warnings
        self.assertEqual(file_warnings(SimpleUploadedFile('x.pdf', b'not a pdf')), [])


class AutoApproveTests(BaseCase):
    def _submit(self, order, msg, tx='NPAUTO12345'):
        return self.client.post(f'/api/v1/orders/{order.id}/pay/', {
            'payment_method': 'mtn', 'customer_phone': '0771111111', 'transaction_id': tx,
            'transaction_message': msg}, format='json')

    def test_matching_sms_approves_and_wrong_amount_does_not(self):
        o = self.make_order()
        merchant = MerchantSettings.get_merchant('mtn')
        name = merchant.merchant_name
        amt = int(o.total_price)
        self.as_user(self.client_user)
        r = self._submit(o, f'You have sent UGX {amt:,} to {name}. Transaction ID NPAUTO12345')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Payment.objects.get().status, 'approved')
        o.refresh_from_db()
        self.assertEqual(o.status, 'paid')

    def test_wrong_amount_stays_pending(self):
        o = self.make_order()
        name = MerchantSettings.get_merchant('mtn').merchant_name
        self.as_user(self.client_user)
        self._submit(o, f'You have sent UGX 1 to {name}. Transaction ID NPAUTO12345')
        self.assertEqual(Payment.objects.get().status, 'pending')


class AssistantV2Tests(BaseCase):
    def chat(self, msg):
        return self.client.post('/api/assistant/chat/', {'message': msg}, format='json')

    def test_stations_no_longer_500_and_quote_works(self):
        self.as_user(self.client_user)
        self.assertEqual(self.chat('stations').status_code, 200)
        r = self.chat('how much is 10 pages double sided')
        self.assertEqual(r.status_code, 200)
        self.assertIn('UGX', r.json()['text'])

    def test_my_orders_and_unknown_falls_back(self):
        o = self.make_order()
        self.as_user(self.client_user)
        self.assertIn(f'#{o.id}', self.chat('my orders').json()['text'])
        self.assertEqual(self.chat('hello there').status_code, 200)

    def test_staff_queue(self):
        self.as_user(self.admin)
        self.assertEqual(self.chat('queue').status_code, 200)


class WalletIssueInvoiceTests(BaseCase):
    def topup(self, amount, tx='NPTOP1234'):
        name = MerchantSettings.get_merchant('mtn').merchant_name
        return self.client.post('/api/v1/wallet/topup/', {
            'payment_method': 'mtn', 'customer_phone': '0771111111', 'transaction_id': tx, 'amount': amount,
            'transaction_message': f'You have sent UGX {amount:,} to {name}. Transaction ID {tx}'}, format='json')

    def test_topup_keeps_balance_after_paying_order(self):
        o = self.make_order()
        total = int(o.total_price)
        self.as_user(self.client_user)
        self.assertEqual(self.topup(total + 700).status_code, 201)
        self.assertEqual(self.client.get('/api/v1/wallet/').json()['balance'], total + 700)
        r = self.client.post(f'/api/v1/orders/{o.id}/pay-wallet/')
        self.assertEqual(r.status_code, 200, r.content)
        o.refresh_from_db()
        self.assertEqual(o.status, 'paid')
        self.assertEqual(self.client.get('/api/v1/wallet/').json()['balance'], 700)   # the extra stays for next time
        self.assertEqual(self.client.post(f'/api/v1/orders/{o.id}/pay-wallet/').status_code, 409)

    def test_wallet_short_balance_and_duplicate_txn(self):
        o = self.make_order()
        self.as_user(self.client_user)
        self.topup(500)
        r = self.client.post(f'/api/v1/orders/{o.id}/pay-wallet/')
        self.assertEqual(r.status_code, 402)
        self.assertEqual(self.topup(500).status_code, 400)

    def test_issue_refund_goes_to_wallet(self):
        o = self.make_order()
        Order.objects.filter(pk=o.pk).update(status='collected', collected_at=timezone.now())
        self.as_user(self.client_user)
        r = self.client.post(f'/api/v1/orders/{o.id}/issues/', {'kind': 'blurry', 'message': 'faint'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        iid = r.json()['issue']['id']
        self.as_user(self.admin)
        r = self.client.post(f'/api/v1/staff/issues/{iid}/', {'action': 'resolve', 'response': 'Sorry', 'credit': 300}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.as_user(self.client_user)
        self.assertEqual(self.client.get('/api/v1/wallet/').json()['balance'], 300)

    def test_invoice_approval_marks_order_paid(self):
        o = self.make_order()
        self.as_user(self.client_user)
        r = self.client.post(f'/api/v1/orders/{o.id}/invoice/', {'department': 'Science'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.as_user(self.admin)
        vid = self.client.get('/api/v1/finance/invoices/').json()['results'][0]['id']
        self.assertEqual(self.client.post(f'/api/v1/finance/invoices/{vid}/', {'action': 'approve'}, format='json').status_code, 200)
        o.refresh_from_db()
        self.assertEqual(o.status, 'paid')

    def test_reports_load(self):
        self.as_user(self.admin)
        for path in ('finance/weekly/', 'finance/agents/', 'finance/summary/', 'finance/topups/', 'staff/issues/'):
            self.assertEqual(self.client.get(f'/api/v1/{path}').status_code, 200, path)
        self.as_user(self.client_user)
        self.assertEqual(self.client.get('/api/v1/orders/wait-estimate/').status_code, 200)



class DropTests(BaseCase):
    def join(self, user, name='Phone', room=None):
        self.as_user(user)
        r = self.client.post('/api/v1/drop/join/', {'name': name, 'room': room}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_two_devices_see_each_other_and_exchange_a_signal(self):
        a = self.join(self.client_user, 'A')
        b = self.join(self.admin, 'B')
        self.as_user(self.client_user)
        peers = self.client.get('/api/v1/drop/poll/', {'id': a['id'], 'secret': a['secret']}).json()['peers']
        self.assertEqual([p['id'] for p in peers], [b['id']])
        r = self.client.post('/api/v1/drop/signal/', {'id': a['id'], 'secret': a['secret'], 'to': b['id'], 'kind': 'request', 'payload': '{"n":1}'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.as_user(self.admin)
        got = self.client.get('/api/v1/drop/poll/', {'id': b['id'], 'secret': b['secret']}).json()['signals']
        self.assertEqual((got[0]['from'], got[0]['kind']), (a['id'], 'request'))
        self.assertEqual(self.client.get('/api/v1/drop/poll/', {'id': b['id'], 'secret': b['secret']}).json()['signals'], [])

    def test_other_room_is_invisible_and_secret_is_required(self):
        a = self.join(self.client_user, 'A')
        b = self.join(self.admin, 'B', room='x9')
        self.as_user(self.client_user)
        self.assertEqual(self.client.get('/api/v1/drop/poll/', {'id': a['id'], 'secret': a['secret']}).json()['peers'], [])
        self.assertEqual(self.client.post('/api/v1/drop/signal/', {'id': a['id'], 'secret': a['secret'], 'to': b['id'], 'kind': 'request'}, format='json').status_code, 404)
        self.assertEqual(self.client.get('/api/v1/drop/poll/', {'id': a['id'], 'secret': 'wrong'}).status_code, 410)


class DropGuestTests(BaseCase):
    def test_guests_can_share_without_an_account(self):
        self.client.credentials()           # no token
        a = self.client.post('/api/v1/drop/join/', {}, format='json')
        b = self.client.post('/api/v1/drop/join/', {'name': 'Bee'}, format='json')
        self.assertEqual((a.status_code, b.status_code), (200, 200), a.content)
        a, b = a.json(), b.json()
        self.assertTrue(a['name'].startswith('Guest'))
        peers = self.client.get('/api/v1/drop/poll/', {'id': a['id'], 'secret': a['secret']}).json()['peers']
        self.assertEqual([p['name'] for p in peers], ['Bee'])
        r = self.client.post('/api/v1/drop/signal/', {'id': a['id'], 'secret': a['secret'], 'to': b['id'], 'kind': 'request'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.client.get('/api/v1/drop/poll/', {'id': b['id'], 'secret': a['secret']}).status_code, 410)



class OutboxTests(BaseCase):
    def test_emails_are_kept_and_sent_by_hand(self):
        from django.core.mail import send_mail
        from django.test import override_settings
        from api.models import OutboxEmail
        with override_settings(EMAIL_BACKEND='api.outbox.OutboxBackend'):
            send_mail('Reset your password', 'Open https://x.test/auth/reset/a/b', 'no@x.test', ['alice@example.com'])
        e = OutboxEmail.objects.get()
        self.assertEqual((e.to, e.kind, e.status), ('alice@example.com', 'reset', 'pending'))
        self.as_user(self.admin)
        r = self.client.get('/api/v1/outbox/')
        self.assertEqual((r.status_code, r.json()['pending']), (200, 1))
        self.assertIn('reset/a/b', r.json()['emails'][0]['body'])
        r = self.client.post(f'/api/v1/outbox/{e.id}/sent/')
        self.assertEqual(r.status_code, 200, r.content)
        e.refresh_from_db()
        self.assertEqual((e.status, e.body), ('sent', ''))       # the link is wiped once sent
        self.as_user(self.client_user)
        self.assertEqual(self.client.get('/api/v1/outbox/').status_code, 403)


class AnnouncementTests(BaseCase):
    def send(self, **kw):
        body = {'subject': 'News', 'body': 'Hi {name}, we are open.', 'audience': 'all'}
        body.update(kw)
        return self.client.post('/api/v1/email/send/', body, format='json')

    def test_only_admin_can_send(self):
        self.as_user(self.client_user)
        self.assertEqual(self.send().status_code, 403)
        self.assertEqual(self.client.get('/api/v1/email/status/').status_code, 403)

    def test_announcement_waits_in_outbox_in_batches(self):
        from api.models import BulkEmail, EmailOptOut, OutboxEmail
        for n in range(42):
            User.objects.create_user(f'u{n}', f'u{n}@example.com', 'secret-pass-1', role='client')
        EmailOptOut.objects.create(user=self.agent)               # switched announcements off
        self.as_user(self.admin)
        r = self.send()
        self.assertEqual(r.status_code, 201, r.content)
        rows = list(OutboxEmail.objects.filter(kind='announce').order_by('id'))
        sizes = [len(x.bcc.split(',')) for x in rows]
        self.assertEqual(sum(sizes), 44)                          # 42 + alice + boss, not the opted-out agent
        self.assertTrue(all(s <= 20 for s in sizes))
        self.assertIn('Hi there', rows[0].body)
        self.assertNotIn('agent@example.com', ','.join(x.bcc for x in rows))
        self.assertEqual(BulkEmail.objects.get().status, 'done')

    def test_test_email_goes_only_to_me(self):
        from api.models import OutboxEmail
        self.as_user(self.admin)
        r = self.send(test=True)
        self.assertEqual((r.status_code, r.json().get('queued')), (200, True))
        row = OutboxEmail.objects.get()
        self.assertEqual((row.to, row.bcc), ('boss@example.com', ''))

    def test_prefs_toggle(self):
        self.as_user(self.client_user)
        self.assertTrue(self.client.get('/api/v1/email/prefs/').json()['announcements'])
        self.assertFalse(self.client.post('/api/v1/email/prefs/', {'announcements': False}, format='json').json()['announcements'])
        self.assertTrue(self.client.post('/api/v1/email/prefs/', {'announcements': True}, format='json').json()['announcements'])


class WorkerTests(BaseCase):
    KEY = 'test-worker-key'

    def setUp(self):
        super().setUp()
        from unittest import mock
        p = mock.patch.dict('os.environ', {'WORKER_KEY': self.KEY})
        p.start()
        self.addCleanup(p.stop)
        self.client.credentials()

    def hdr(self, key=None):
        return {'HTTP_X_WORKER_KEY': key or self.KEY}

    def test_needs_the_key(self):
        self.assertEqual(self.client.get('/api/v1/worker/whatsapp/next/').status_code, 401)
        self.assertEqual(self.client.get('/api/v1/worker/outbox/next/', **self.hdr('wrong')).status_code, 401)

    def test_whatsapp_queue_roundtrip(self):
        from api.models import WhatsAppQueue
        from api.whatsapp import send_whatsapp, worker_online
        ok, why = send_whatsapp('0772123456', 'PrintHub: your order is ready')
        self.assertEqual((ok, why), (True, ''))
        self.assertEqual(WhatsAppQueue.objects.get().phone, '256772123456')
        r = self.client.get('/api/v1/worker/whatsapp/next/', **self.hdr())
        self.assertEqual(r.status_code, 200, r.content)
        msgs = r.json()['messages']
        self.assertEqual([m['to'] for m in msgs], ['256772123456'])
        self.assertTrue(worker_online())
        # claimed rows are not handed out again straight away
        self.assertEqual(self.client.get('/api/v1/worker/whatsapp/next/', **self.hdr()).json()['messages'], [])
        r = self.client.post(f"/api/v1/worker/whatsapp/{msgs[0]['id']}/done/", {'ok': True}, format='json', **self.hdr())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(WhatsAppQueue.objects.get().status, 'sent')

    def test_outbox_email_roundtrip_and_failures(self):
        from api.models import OutboxEmail
        a = OutboxEmail.objects.create(to='alice@example.com', subject='Reset', body='link', kind='reset')
        b = OutboxEmail.objects.create(to='bad@example', subject='Hi', body='x')
        r = self.client.get('/api/v1/worker/outbox/next/', **self.hdr())
        self.assertEqual(sorted(e['id'] for e in r.json()['emails']), [a.id, b.id])
        self.client.post(f'/api/v1/worker/outbox/{a.id}/done/', {'ok': True}, format='json', **self.hdr())
        self.client.post(f'/api/v1/worker/outbox/{b.id}/done/', {'ok': False, 'error': 'refused', 'permanent': True}, format='json', **self.hdr())
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual((a.status, a.body), ('sent', ''))
        self.assertEqual((b.status, b.error, b.tries), ('pending', 'refused', 3))
        self.assertEqual(self.client.get('/api/v1/worker/outbox/next/', **self.hdr()).json()['emails'], [])


class CaresTests(BaseCase):
    def credit_wallet(self, amt):
        from api import wallet
        wallet.credit(self.client_user, amt, 'topup', 't')

    def test_overview_is_public(self):
        r = self.client.get('/api/v1/care/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['totals']['raised'], 0)

    def test_momo_gift_waits_then_counts_after_admin_confirms(self):
        r = self.client.post('/api/v1/care/donate/', {'amount': 5000, 'payment_method': 'mtn', 'customer_phone': '0772000000',
                                                      'transaction_id': 'abc123', 'name': 'Sam'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(self.client.get('/api/v1/care/').json()['totals']['raised'], 0)
        dup = self.client.post('/api/v1/care/donate/', {'amount': 5000, 'payment_method': 'mtn', 'customer_phone': '0772000000',
                                                        'transaction_id': 'ABC123'}, format='json')
        self.assertEqual(dup.status_code, 400)
        self.as_user(self.client_user)
        self.assertEqual(self.client.get('/api/v1/care/admin/').status_code, 403)
        self.as_user(self.admin)
        gid = r.json()['donation']['id']
        self.assertEqual(self.client.post('/api/v1/care/admin/act/', {'action': 'confirm', 'id': gid}, format='json').status_code, 200)
        self.client.credentials()
        t = self.client.get('/api/v1/care/').json()
        self.assertEqual(t['totals']['raised'], 5000)
        self.assertEqual(t['recent'][0]['who'], 'Sam')

    def test_anonymous_gift_hides_name(self):
        from api.models import CareDonation
        CareDonation.objects.create(name='Secret', anonymous=True, amount=1000, method='cash', status='confirmed')
        self.assertEqual(self.client.get('/api/v1/care/').json()['recent'][0]['who'], 'Anonymous')

    def test_wallet_gift_needs_login_and_balance(self):
        body = {'amount': 1000, 'payment_method': 'wallet'}
        self.assertEqual(self.client.post('/api/v1/care/donate/', body, format='json').status_code, 401)
        self.as_user(self.client_user)
        self.assertEqual(self.client.post('/api/v1/care/donate/', body, format='json').status_code, 402)
        self.credit_wallet(3000)
        self.assertEqual(self.client.post('/api/v1/care/donate/', body, format='json').status_code, 201)
        from api import wallet
        self.assertEqual(wallet.balance(self.client_user), 2000)
        self.assertEqual(self.client.get('/api/v1/care/').json()['totals']['raised'], 1000)

    def test_roundup_on_wallet_payment(self):
        from api import wallet
        self.as_user(self.client_user)
        o = self.make_order(total_price=2000)
        self.credit_wallet(2500)
        r = self.client.post(f'/api/v1/orders/{o.id}/pay-wallet/', {'roundup': 500}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(wallet.balance(self.client_user), 0)
        self.assertEqual(self.client.get('/api/v1/care/').json()['totals']['raised'], 500)

    def test_roundup_skipped_when_wallet_too_small(self):
        from api import wallet
        self.as_user(self.client_user)
        o = self.make_order(total_price=2000)
        self.credit_wallet(2100)
        r = self.client.post(f'/api/v1/orders/{o.id}/pay-wallet/', {'roundup': 500}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(wallet.balance(self.client_user), 100)
        self.assertEqual(self.client.get('/api/v1/care/').json()['totals']['raised'], 0)

    def test_admin_spend_school_report(self):
        self.as_user(self.admin)
        a = self.client.post('/api/v1/care/admin/act/', {'action': 'school', 'name': 'Kabale Primary', 'goal': 100000}, format='json')
        self.assertEqual(a.status_code, 201, a.content)
        sid = self.client.get('/api/v1/care/admin/').json()['schools'][0]['id']
        self.client.post('/api/v1/care/admin/act/', {'action': 'cash', 'amount': 20000, 'school_id': sid, 'name': 'Leo Club'}, format='json')
        s = self.client.post('/api/v1/care/admin/act/', {'action': 'spend', 'amount': 8000, 'description': 'Story books',
                                                         'category': 'books', 'school_id': sid, 'receipt': 'R-17'}, format='json')
        self.assertEqual(s.status_code, 201, s.content)
        bad = self.client.post('/api/v1/care/admin/act/', {'action': 'spend', 'amount': 0, 'description': ''}, format='json')
        self.assertEqual(bad.status_code, 400)
        d = self.client.get('/api/v1/care/admin/').json()
        self.assertEqual(d['totals'], {'raised': 20000, 'spent': 8000, 'available': 12000, 'supporters': 1})
        self.assertEqual(d['schools'][0]['raised'], 20000)
        self.assertEqual(d['report']['spent'], 8000)
        self.assertEqual(d['report']['without_receipt'], 0)

    def test_volunteer_signup(self):
        r = self.client.post('/api/v1/care/volunteer/', {'name': 'Joy', 'phone': '0701234567'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(self.client.post('/api/v1/care/volunteer/', {'name': ''}, format='json').status_code, 400)
        self.as_user(self.admin)
        self.assertEqual(len(self.client.get('/api/v1/care/admin/').json()['volunteers']), 1)


class LinkPreviewTests(BaseCase):
    def test_pages_get_their_own_preview_tags(self):
        import tempfile
        from pathlib import Path
        from django.test import override_settings
        d = Path(tempfile.mkdtemp())
        (d / 'index.html').write_text('<html><head><title>PrintHub - Kabale University printing</title>'
                                      '<meta name="description" content="old" /></head><body></body></html>')
        with override_settings(FRONTEND_DIST=d, SITE_URL='https://www.printhubug.com'):
            r = self.client.get('/track')
            html = r.content.decode()
            self.assertEqual(r.status_code, 200)
            self.assertIn('<meta property="og:title" content="Track your print order - PrintHub" />', html)
            self.assertIn('og:image" content="https://www.printhubug.com/icon-512.png', html)
            self.assertEqual(html.count('<title>'), 1)
            self.assertIn('<title>Track your print order - PrintHub</title>', html)
            c = self.client.get('/cares').content.decode()
            self.assertIn('UGX 0 raised so far', c)
            self.assertIn('property="og:url" content="https://www.printhubug.com/cares"', c)
            o = self.client.get('/orders/5').content.decode()
            self.assertIn('og:title" content="PrintHub - Kabale University printing"', o)
        shutil.rmtree(d, ignore_errors=True)


class CaresMoreTests(BaseCase):
    def setUp(self):
        super().setUp()
        from api import wallet
        wallet.credit(self.client_user, 5000, 'topup', 't')

    def test_fund_account_replaces_printing_number(self):
        self.as_user(self.admin)
        r = self.client.post('/api/v1/care/admin/act/', {'action': 'settings', 'title': 'Cares', 'mtn_phone': '0779999999', 'mtn_name': 'Kids Fund'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.client.credentials()
        m = {x['method']: x for x in self.client.get('/api/v1/care/').json()['merchants']}
        self.assertEqual(m['mtn']['phone'], '0779999999')
        self.assertTrue(m['mtn']['fund'])

    def test_thank_you_notification_on_confirm_and_wallet_gift(self):
        from notifications.models import Notification
        self.as_user(self.client_user)
        self.client.post('/api/v1/care/donate/', {'amount': 1000, 'payment_method': 'wallet'}, format='json')
        self.assertEqual(Notification.objects.filter(user=self.client_user, notification_type='care_thanks').count(), 1)
        g = self.client.post('/api/v1/care/donate/', {'amount': 2000, 'payment_method': 'mtn', 'customer_phone': '0772000000', 'transaction_id': 'TX9'}, format='json').json()['donation']['id']
        self.as_user(self.admin)
        self.client.post('/api/v1/care/admin/act/', {'action': 'confirm', 'id': g}, format='json')
        self.assertEqual(Notification.objects.filter(user=self.client_user, notification_type='care_thanks').count(), 2)

    def test_story_with_photo_and_receipt_photo(self):
        pic = 'data:image/jpeg;base64,/9j/4AAQSkZJRg=='
        self.as_user(self.admin)
        r = self.client.post('/api/v1/care/admin/act/', {'action': 'update', 'title': 'Reading day', 'body': 'Fun', 'photo': pic}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        bad = self.client.post('/api/v1/care/admin/act/', {'action': 'update', 'title': 'x', 'photo': 'http://evil/x.js'}, format='json')
        self.assertEqual(bad.status_code, 400)
        self.client.post('/api/v1/care/admin/act/', {'action': 'spend', 'amount': 500, 'description': 'Pens', 'receipt_photo': pic}, format='json')
        self.client.credentials()
        d = self.client.get('/api/v1/care/').json()
        self.assertTrue(d['updates'][0]['has_photo'])
        self.assertTrue(d['spending'][0]['has_photo'])
        img = self.client.get(f"/api/v1/care/photo/update/{d['updates'][0]['id']}/")
        self.assertEqual((img.status_code, img['Content-Type']), (200, 'image/jpeg'))
        self.assertEqual(self.client.get('/api/v1/care/photo/receipt/99999/').status_code, 404)

    def test_referral_pledge_after_first_paid_order(self):
        from referrals.models import Referral
        from payments.models import Payment
        from api.models import CareDonation
        from api.views_payments import _approve
        Referral.objects.create(referrer=self.client_user, referee=self.agent, status='registered')
        o = self.make_order(user=self.agent)
        p = Payment.objects.create(order=o, user=self.agent, amount=2000, payment_method='mtn', payment_type='full',
                                   customer_phone='0772000000', transaction_id='R1', status='pending')
        self.assertTrue(_approve(p, self.admin))
        pl = CareDonation.objects.get(source='referral')
        self.assertEqual((pl.status, float(pl.amount), pl.user_id), ('pledged', 200.0, self.client_user.id))
        self.assertEqual(self.client.get('/api/v1/care/').json()['totals']['raised'], 0)
        self.as_user(self.admin)
        self.client.post('/api/v1/care/admin/act/', {'action': 'pledge_paid', 'id': pl.id}, format='json')
        self.assertEqual(self.client.get('/api/v1/care/').json()['totals']['raised'], 200)

    def test_client_error_reports_group_and_admin_only(self):
        body = {'kind': 'crash', 'message': 'x is undefined', 'page': 'https://www.printhubug.com/orders/12?a=1', 'source': 'Orders.jsx:10'}
        self.assertEqual(self.client.post('/api/v1/client-errors/', body, format='json').status_code, 200)
        body['page'] = 'https://www.printhubug.com/orders/77'
        self.client.post('/api/v1/client-errors/', body, format='json')
        self.assertEqual(self.client.post('/api/v1/client-errors/', {'message': ''}, format='json').status_code, 400)
        self.as_user(self.client_user)
        self.assertEqual(self.client.get('/api/v1/staff/client-errors/').status_code, 403)
        self.as_user(self.admin)
        r = self.client.get('/api/v1/staff/client-errors/').json()
        self.assertEqual(r['open'], 1)
        row = r['results'][0]
        self.assertEqual((row['count'], row['page']), (2, '/orders/:id'))
        self.client.post(f"/api/v1/staff/client-errors/{row['id']}/", {'action': 'resolve'}, format='json')
        self.assertEqual(self.client.get('/api/v1/staff/client-errors/').json()['open'], 0)

    def test_my_giving_summary(self):
        self.as_user(self.client_user)
        self.client.post('/api/v1/care/donate/', {'amount': 1000, 'payment_method': 'wallet'}, format='json')
        r = self.client.get('/api/v1/care/mine/').json()
        self.assertEqual((r['given'], r['gifts']), (1000, 1))


class MobileApiTests(BaseCase):
    def test_expo_token_save_and_remove(self):
        from api.models import ExpoPushToken
        self.as_user(self.client_user)
        tok = 'ExponentPushToken[abc123]'
        self.assertEqual(self.client.post('/api/v1/notifications/expo-token/', {'token': 'nope'}, format='json').status_code, 400)
        self.assertEqual(self.client.post('/api/v1/notifications/expo-token/', {'token': tok, 'platform': 'android'}, format='json').status_code, 200)
        self.assertEqual(ExpoPushToken.objects.filter(user=self.client_user).count(), 1)
        self.client.delete('/api/v1/notifications/expo-token/', {'token': tok}, format='json')
        self.assertEqual(ExpoPushToken.objects.count(), 0)

    def test_version_is_public(self):
        r = self.client.get('/api/v1/app/version/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('latest', r.json())

    def test_delete_account_needs_password_and_erases_details(self):
        self.as_user(self.client_user)
        self.assertEqual(self.client.post('/api/v1/auth/delete-account/', {'password': 'wrong'}, format='json').status_code, 400)
        r = self.client.post('/api/v1/auth/delete-account/', {'password': 'secret-pass-1'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.client_user.refresh_from_db()
        self.assertFalse(self.client_user.is_active)
        self.assertEqual(self.client_user.email, f'deleted-{self.client_user.pk}@deleted.invalid')
        self.client.credentials()
        login = self.client.post('/api/v1/auth/login/', {'username': 'alice', 'password': 'secret-pass-1'}, format='json')
        self.assertIn(login.status_code, (400, 401, 403))

    def test_staff_cannot_self_delete(self):
        self.as_user(self.admin)
        self.assertEqual(self.client.post('/api/v1/auth/delete-account/', {'password': 'secret-pass-1'}, format='json').status_code, 403)

    def test_push_is_sent_for_new_notification(self):
        from unittest import mock
        from api.models import ExpoPushToken
        from notifications.models import Notification
        ExpoPushToken.objects.create(user=self.client_user, token='ExponentPushToken[zzz]')
        with mock.patch('api.expo_push._send') as sent, mock.patch('api.expo_push.threading.Thread') as th, \
                mock.patch('api.expo_push.transaction.on_commit', side_effect=lambda f: f()):
            Notification.create_notification(self.client_user, 'order_ready', 'Ready', 'Your order is ready', '/orders/1')
        self.assertTrue(th.called)


class TelegramTests(BaseCase):
    def setUp(self):
        super().setUp()
        import os
        from unittest import mock
        self.sent = []
        env = mock.patch.dict(os.environ, {'TELEGRAM_BOT_TOKEN': '123:abc', 'TELEGRAM_SYNC': '1'})
        env.start()
        self.addCleanup(env.stop)

        def fake(method, payload=None):
            self.sent.append((method, payload or {}))
            return {'ok': True, 'result': {'username': 'printhub_bot'}}
        p = mock.patch('api.telegram.call', side_effect=fake)
        p.start()
        self.addCleanup(p.stop)
        from api import telegram
        telegram._bot.clear()
        self.hook = {'HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN': telegram.webhook_secret()}
        self.client.credentials()

    def texts(self, method='sendMessage'):
        return [p for m, p in self.sent if m == method]

    def post_update(self, update, key=True):
        return self.client.post('/api/v1/telegram/webhook/', update, format='json', **(self.hook if key else {}))

    def link(self, user, tg_id, chat_id=None):
        from api.models import TelegramLink
        return TelegramLink.objects.create(user=user, chat_id=chat_id or tg_id, tg_user_id=tg_id)

    def test_webhook_needs_the_secret(self):
        self.assertEqual(self.post_update({}, key=False).status_code, 401)
        self.assertEqual(self.post_update({}).status_code, 200)

    def test_staff_links_with_code_from_the_app(self):
        from api.models import TelegramLink
        self.as_user(self.admin)
        r = self.client.post('/api/v1/telegram/link-code/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        code = r.json()['code']
        self.assertIn('t.me/printhub_bot?start=' + code, r.json()['url'])
        self.client.credentials()
        self.post_update({'message': {'chat': {'id': 555, 'type': 'private'}, 'from': {'id': 555, 'username': 'boss'}, 'text': f'/start {code}'}})
        self.assertEqual(TelegramLink.objects.get(user=self.admin).chat_id, 555)
        self.post_update({'message': {'chat': {'id': 556, 'type': 'private'}, 'from': {'id': 556}, 'text': f'/start {code}'}})   # code works once
        self.assertEqual(TelegramLink.objects.count(), 1)

    def test_admin_links_station_group_and_orders_go_there(self):
        from api.models import TelegramChat
        from stations.models import Station
        st = Station.objects.first()
        self.link(self.admin, 700)
        self.as_user(self.admin)
        code = self.client.post('/api/v1/telegram/chat-code/', {'kind': 'station', 'station_id': st.id}, format='json').json()['code']
        self.client.credentials()
        self.post_update({'message': {'chat': {'id': -900, 'type': 'group', 'title': 'Main desk'}, 'from': {'id': 700}, 'text': f'/link@printhub_bot {code}'}})
        self.assertEqual(TelegramChat.objects.get().station_id, st.id)
        o = self.make_order(station=st)
        o.status = 'paid'
        o.save()
        sent = [p for p in self.texts() if p['chat_id'] == -900]
        self.assertTrue(any(f'#{o.id}' in p['text'] for p in sent), self.sent)
        self.assertIn('Start printing', json.dumps(sent[-1]))

    def test_non_admin_cannot_link_a_group(self):
        from api.models import TelegramChat
        from api import telegram
        self.link(self.agent, 701)
        code = telegram.new_code('admin')
        self.post_update({'message': {'chat': {'id': -901, 'type': 'group'}, 'from': {'id': 701}, 'text': f'/link {code}'}})
        self.assertEqual(TelegramChat.objects.count(), 0)

    def test_payment_alert_and_admin_approves_with_button(self):
        from payments.models import Payment
        self.link(self.admin, 800)
        o = self.make_order(user=self.client_user)
        p = Payment.objects.create(order=o, user=self.client_user, amount=o.total_price, payment_method='mtn', payment_type='full',
                                   customer_phone='0772000000', transaction_id='TG1', status='pending')
        self.assertTrue(any('Payment to check' in x['text'] and x['chat_id'] == 800 for x in self.texts()))
        self.post_update({'callback_query': {'id': 'c1', 'from': {'id': 800}, 'data': f'p:approve:{p.id}', 'message': {'message_id': 5, 'chat': {'id': 800}}}})
        p.refresh_from_db(); o.refresh_from_db()
        self.assertEqual((p.status, o.status), ('approved', 'paid'))

    def test_unlinked_person_cannot_press_buttons(self):
        from payments.models import Payment
        o = self.make_order(user=self.client_user)
        p = Payment.objects.create(order=o, user=self.client_user, amount=o.total_price, payment_method='mtn', payment_type='full',
                                   customer_phone='0772000000', transaction_id='TG2', status='pending')
        self.post_update({'callback_query': {'id': 'c2', 'from': {'id': 999}, 'data': f'p:approve:{p.id}', 'message': {'message_id': 1, 'chat': {'id': 999}}}})
        p.refresh_from_db()
        self.assertEqual(p.status, 'pending')

    def test_agent_button_only_for_own_station(self):
        from stations.models import Station
        mine, other = Station.objects.all()[:2]
        self.agent.station = mine
        self.agent.save()
        self.link(self.agent, 802)
        o = self.make_order(station=other)
        o.status = 'paid'
        o.save()
        self.post_update({'callback_query': {'id': 'c3', 'from': {'id': 802}, 'data': f'o:printing:{o.id}', 'message': {'message_id': 1, 'chat': {'id': 802}}}})
        o.refresh_from_db()
        self.assertEqual(o.status, 'paid')
        o2 = self.make_order(station=mine)
        o2.status = 'paid'
        o2.save()
        self.post_update({'callback_query': {'id': 'c4', 'from': {'id': 802}, 'data': f'o:printing:{o2.id}', 'message': {'message_id': 1, 'chat': {'id': 802}}}})
        o2.refresh_from_db()
        self.assertEqual(o2.status, 'printing')

    def test_setup_registers_webhook_with_secret(self):
        self.as_user(self.admin)
        r = self.client.post('/api/v1/telegram/setup/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        hook = self.texts('setWebhook')[0]
        self.assertTrue(hook['url'].endswith('/api/v1/telegram/webhook/'))
        self.assertTrue(hook['secret_token'])
        self.as_user(self.client_user)
        self.assertEqual(self.client.post('/api/v1/telegram/setup/', {}, format='json').status_code, 403)

    # ---------------------------------------------------------------- the advanced bot

    def say(self, tg_id, text, private=True):
        self.sent.clear()
        self.post_update({'message': {'chat': {'id': tg_id, 'type': 'private' if private else 'group'}, 'from': {'id': tg_id}, 'text': text}})
        return self.texts()

    def test_unlinked_person_gets_no_data(self):
        out = self.say(910, '/queue')
        self.assertIn('Link your PrintHub account', out[-1]['text'])
        out = self.say(910, '12345')                          # plain text from a stranger only brings the join button, never data
        self.assertEqual(len(out), 1)
        self.assertIn('request_contact', json.dumps(out[0]))
        self.assertNotIn('Order', out[0]['text'])

    def test_queue_find_and_order_by_typing(self):
        self.link(self.admin, 911)
        o = self.make_order(status='paid')
        self.assertIn(f'#{o.id}', self.say(911, '/queue')[-1]['text'])
        self.assertIn('Start', json.dumps(self.texts()[-1]))
        self.assertIn(f'Order #{o.id}', self.say(911, str(o.id))[-1]['text'])
        self.assertIn(self.client_user.username, self.say(911, f'/find {self.client_user.username}')[-1]['text'])

    def test_agent_sees_only_their_station(self):
        from stations.models import Station
        self.link(self.agent, 912)
        other = Station.objects.create(name='Other desk')
        mine = self.make_order(status='paid', station=self.agent.station)
        theirs = self.make_order(status='paid', station=other)
        text = self.say(912, '/queue')[-1]['text']
        self.assertIn(f'#{mine.id}', text)
        self.assertNotIn(f'#{theirs.id}', text)
        self.assertIn('No order', self.say(912, f'/order {theirs.id}')[-1]['text'])
        self.assertIn('Only admins', self.say(912, '/pending')[-1]['text'])
        self.assertIn('Only admins', self.say(912, '/stats')[-1]['text'])

    def test_pending_shows_buttons_and_topup_can_be_approved(self):
        from api import wallet
        from api.models import TopUp
        self.link(self.admin, 913)
        t = TopUp.objects.create(user=self.client_user, amount=5000, payment_method='mtn', transaction_id='TX1')
        self.say(913, '/pending')
        self.assertIn(f't:approve:{t.id}', json.dumps(self.texts()[-1]))
        before = wallet.balance(self.client_user)
        self.post_update({'callback_query': {'id': 'c1', 'from': {'id': 913}, 'data': f't:approve:{t.id}', 'message': {'message_id': 1, 'chat': {'id': 913}}}})
        t.refresh_from_db()
        self.assertEqual(t.status, 'approved')
        self.assertEqual(wallet.balance(self.client_user) - before, 5000)
        self.post_update({'callback_query': {'id': 'c2', 'from': {'id': 913}, 'data': f't:approve:{t.id}', 'message': {'message_id': 1, 'chat': {'id': 913}}}})
        self.assertEqual(wallet.balance(self.client_user) - before, 5000)         # pressing twice never pays twice

    def test_agent_cannot_approve_a_topup(self):
        from api.models import TopUp
        self.link(self.agent, 914)
        t = TopUp.objects.create(user=self.client_user, amount=5000, payment_method='mtn', transaction_id='TX2')
        self.post_update({'callback_query': {'id': 'c3', 'from': {'id': 914}, 'data': f't:approve:{t.id}', 'message': {'message_id': 1, 'chat': {'id': 914}}}})
        t.refresh_from_db()
        self.assertEqual(t.status, 'pending')

    def test_mute_stops_alerts_but_commands_still_work(self):
        from api import telegram
        self.link(self.admin, 915)
        self.say(915, '/mute')
        self.assertEqual(telegram._chats_for('admin'), [])
        self.assertIn('/queue', self.say(915, '/help')[-1]['text'])
        self.say(915, '/unmute')
        self.assertEqual(telegram._chats_for('admin'), [915])

    def test_stats_status_wallet_cares_for_admin(self):
        self.link(self.admin, 916)
        for c in ('/stats', '/status', '/today', '/week', '/cares', '/overdue', '/issues', '/menu', f'/wallet {self.client_user.username}'):
            out = self.say(916, c)
            self.assertTrue(out, c)
        self.assertIn('Health', self.say(916, '/status')[-1]['text'])

    def test_setup_registers_the_command_list(self):
        self.as_user(self.admin)
        self.client.post('/api/v1/telegram/setup/', {}, format='json')
        cmds = self.texts('setMyCommands')[0]['commands']
        self.assertIn('queue', [c['command'] for c in cmds])

    def test_tick_needs_key_warns_about_late_orders_once_and_sends_one_summary(self):
        import os
        from datetime import timedelta
        from unittest import mock
        from django.utils import timezone
        self.link(self.admin, 917)
        o = self.make_order(status='paid')
        type(o).objects.filter(pk=o.pk).update(paid_at=timezone.now() - timedelta(hours=5))
        with mock.patch.dict(os.environ, {'WORKER_KEY': 'k-123', 'TELEGRAM_DIGEST_HOUR': '0'}):
            self.client.credentials()
            self.assertEqual(self.client.get('/api/v1/telegram/tick/').status_code, 401)
            self.assertEqual(self.client.get('/api/v1/telegram/tick/', HTTP_X_WORKER_KEY='wrong').status_code, 401)
            self.sent.clear()
            r = self.client.get('/api/v1/telegram/tick/?k=k-123')
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual(r.json()['late'], 1)
            self.assertTrue(r.json()['digest'])
            late = [p for p in self.texts() if 'is late' in p['text']]
            self.assertEqual(len(late), 1)
            self.sent.clear()
            r2 = self.client.get('/api/v1/telegram/tick/', HTTP_X_WORKER_KEY='k-123')
            self.assertEqual((r2.json()['late'], r2.json()['digest']), (0, False))
            self.assertEqual(self.texts(), [])

    # ---------------------------------------------------------------- joining, ordering and files in the bot

    def press(self, tg_id, data, message_id=7):
        self.sent.clear()
        return self.post_update({'callback_query': {'id': 'x', 'from': {'id': tg_id}, 'data': data, 'message': {'message_id': message_id, 'chat': {'id': tg_id}}}})

    def share_phone(self, tg_id, phone, own=True):
        self.sent.clear()
        self.post_update({'message': {'chat': {'id': tg_id, 'type': 'private'}, 'from': {'id': tg_id, 'username': 'p'},
                                      'contact': {'phone_number': phone, 'user_id': tg_id if own else 1}}})
        return self.texts()

    def test_client_and_agent_join_with_their_phone_and_admins_hear_about_agents(self):
        from api.models import TelegramLink
        self.link(self.admin, 920)
        self.client_user.phone_number = '0771234567'
        self.client_user.save()
        self.agent.phone_number = '0752111222'
        self.agent.save()
        self.share_phone(921, '+256771234567', own=False)
        self.assertEqual(TelegramLink.objects.filter(user=self.client_user).count(), 0)       # someone else's contact is refused
        self.share_phone(921, '+256771234567')
        self.assertEqual(TelegramLink.objects.get(user=self.client_user).chat_id, 921)
        out = self.share_phone(922, '256752111222')
        self.assertTrue(TelegramLink.objects.filter(user=self.agent).exists())
        admin_msgs = [p for p in out if p['chat_id'] == 920]
        self.assertTrue(admin_msgs and 'u:unlink' in json.dumps(admin_msgs[-1]))
        self.press(920, f'u:unlink:{self.agent.id}')
        self.assertFalse(TelegramLink.objects.filter(user=self.agent).exists())
        self.assertIn('could not find', self.share_phone(923, '+256700000000')[-1]['text'])

    def test_stranger_is_asked_to_join_and_cannot_use_staff_commands(self):
        out = self.say(930, '/start')
        self.assertIn('request_contact', json.dumps(out[-1]))
        self.link(self.client_user, 931)
        self.assertEqual(self.say(931, '/queue'), [])
        self.assertIn('/orders', self.say(931, '/menu')[-1]['text'])

    def test_client_orders_by_sending_a_file_and_pays_from_wallet(self):
        from unittest import mock
        from api import wallet
        from orders.models import Order
        self.client_user.phone_number = '0771234567'
        self.client_user.save()
        self.link(self.client_user, 940)
        wallet.credit(self.client_user, 50000, 'topup', 't', 'test')
        with mock.patch('api.telegram.download', return_value=b'%PDF-1.4\n%%EOF\n'):
            self.sent.clear()
            self.post_update({'message': {'chat': {'id': 940, 'type': 'private'}, 'from': {'id': 940},
                                          'document': {'file_id': 'F1', 'file_name': 'notes.pdf', 'file_size': 2000}}})
            panel = self.texts()[-1]
            self.assertIn('notes.pdf', panel['text'])
            self.press(940, f'c:st:{self.station.id}')
            self.press(940, 'c:col:1')
            self.assertIn('Colour', self.texts('editMessageText')[-1]['text'])
            self.press(940, 'c:cp:2')
            self.press(940, 'c:go:0')
        o = Order.objects.filter(client=self.client_user).order_by('-id').first()
        self.assertIsNotNone(o, self.texts('answerCallbackQuery'))
        self.assertEqual((o.copies, o.is_color, o.station_id, o.status), (2, True, self.station.id, 'pending'))
        self.assertIn(f'c:wallet:{o.id}', json.dumps(self.texts()[-1]))
        self.press(940, f'c:wallet:{o.id}')
        o.refresh_from_db()
        self.assertEqual(o.status, 'paid')
        self.assertTrue(any('Payment received' in p['text'] for p in self.texts() if p['chat_id'] == 940))

    def test_oversize_or_wrong_file_is_refused(self):
        self.link(self.client_user, 941)
        self.sent.clear()
        self.post_update({'message': {'chat': {'id': 941, 'type': 'private'}, 'from': {'id': 941}, 'document': {'file_id': 'F', 'file_name': 'big.pdf', 'file_size': 50 * 1024 * 1024}}})
        self.assertIn('over 10 MB', self.texts()[-1]['text'])
        self.post_update({'message': {'chat': {'id': 941, 'type': 'private'}, 'from': {'id': 941}, 'document': {'file_id': 'F', 'file_name': 'virus.exe', 'file_size': 100}}})
        self.assertIn('PDF, Word', self.texts()[-1]['text'])

    def test_agent_downloads_documents_for_their_own_station_only(self):
        from unittest import mock
        from stations.models import Station
        self.link(self.agent, 950)
        other = Station.objects.create(name='Far desk')
        mine = self.make_order(status='paid', station=self.agent.station)
        theirs = self.make_order(status='paid', station=other)
        with mock.patch('api.telegram.send_document', return_value={'ok': True}) as sd:
            self.press(950, f'd:file:{mine.id}')
            self.assertEqual(sd.call_count, 1)
            self.assertEqual(sd.call_args[0][0], 950)
            self.press(950, f'd:file:{theirs.id}')
            self.assertEqual(sd.call_count, 1)
            self.say(950, f'/file {mine.id}')
            self.assertEqual(sd.call_count, 2)

    def test_agent_runs_status_commands_for_own_station(self):
        from stations.models import Station
        self.link(self.agent, 951)
        mine = self.make_order(status='paid', station=self.agent.station)
        theirs = self.make_order(status='paid', station=Station.objects.create(name='Far desk'))
        self.say(951, f'/printing {mine.id}')
        mine.refresh_from_db()
        self.assertEqual(mine.status, 'printing')
        self.assertIn('No order', self.say(951, f'/ready {theirs.id}')[-1]['text'])
        theirs.refresh_from_db()
        self.assertEqual(theirs.status, 'paid')

    def test_client_is_told_when_order_is_ready(self):
        self.link(self.client_user, 960)
        o = self.make_order()
        o.status = 'ready'
        o.save()
        mine = [p for p in self.texts() if p['chat_id'] == 960]
        self.assertTrue(mine and 'is ready' in mine[-1]['text'] and 'Pickup code' in mine[-1]['text'])

    # ---------------------------------------------------------------- one-tap join and Telegram notifications

    def test_any_user_gets_a_join_link_and_start_connects_them(self):
        from api.models import TelegramLink
        self.as_user(self.client_user)
        st = self.client.get('/api/v1/telegram/status/').json()
        self.assertEqual((st['configured'], st['linked'], st['staff']), (True, False, False))
        r = self.client.post('/api/v1/telegram/link-code/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        code = r.json()['code']
        self.assertEqual(r.json()['url'], f'https://t.me/printhub_bot?start={code}')
        self.client.credentials()
        out = self.say(970, f'/start {code}')
        self.assertEqual(TelegramLink.objects.get(user=self.client_user).chat_id, 970)
        self.assertTrue(any('connected' in p['text'] for p in out))
        self.assertTrue(any('/orders' in p['text'] for p in out))
        self.as_user(self.client_user)
        self.assertTrue(self.client.get('/api/v1/telegram/status/').json()['linked'])
        self.client.post('/api/v1/telegram/unlink/', {}, format='json')
        self.assertFalse(TelegramLink.objects.filter(user=self.client_user).exists())

    def test_notifications_are_copied_to_telegram_unless_muted(self):
        from notifications.models import Notification
        self.link(self.client_user, 971)
        self.sent.clear()
        Notification.create_notification(user=self.client_user, notification_type='order_status', title='Order Printing', message='Order #5 is being printed.', link='/orders/5')
        mine = [p for p in self.texts() if p['chat_id'] == 971]
        self.assertTrue(mine and 'Order Printing' in mine[-1]['text'])
        self.say(971, '/mute')
        self.sent.clear()
        Notification.create_notification(user=self.client_user, notification_type='order_status', title='Order Delayed', message='x')
        self.assertEqual([p for p in self.texts() if p['chat_id'] == 971], [])

    def test_ready_notice_is_not_sent_twice(self):
        from notifications.models import Notification
        self.link(self.client_user, 972)
        self.sent.clear()
        Notification.create_notification(user=self.client_user, notification_type='order_ready', title='Order Ready for Pickup', message='x')
        Notification.create_notification(user=self.client_user, notification_type='order_status', title='Order Ready for Pickup', message='x')
        self.assertEqual([p for p in self.texts() if p['chat_id'] == 972], [])

    def test_whatsapp_steps_aside_for_people_on_telegram(self):
        from unittest import mock
        from api.models import WhatsAppOptIn
        from notifications.models import Notification
        WhatsAppOptIn.objects.create(user=self.client_user, enabled=True)
        with mock.patch('api.whatsapp.configured', return_value=True), \
                mock.patch('api.whatsapp.transaction.on_commit', side_effect=lambda f: f()), \
                mock.patch('api.whatsapp.threading') as th_mod:
            th = th_mod.Thread
            Notification.create_notification(user=self.client_user, notification_type='order_status', title='A', message='b')
            self.assertEqual(th.call_count, 1)                   # not on Telegram yet: WhatsApp is used
            self.link(self.client_user, 973)
            Notification.create_notification(user=self.client_user, notification_type='order_status', title='C', message='d')
            self.assertEqual(th.call_count, 1)                   # on Telegram now: WhatsApp stays quiet

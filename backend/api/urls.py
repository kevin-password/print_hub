from django.urls import path

from . import views_extra as extra
from . import views_email as mail
from . import views_outbox as outbox
from . import views_worker as worker
from . import views_care as cares
from . import views_errors as errs
from . import views_mobile as mobile
from . import views_telegram as telegram_views
from . import views_momo
from . import views_more as more
from . import views_drop as drop
from . import (views_auth as auth, views_finance as fin, views_misc as misc, views_orders as orders,
               views_payments as pay, views_public as public, views_staff as staff)

urlpatterns = [
    # ---- public
    path('health/', public.health),
    path('config/', public.config),
    path('stations/', public.stations),
    path('pricing/quote/', public.quote),
    path('track/', public.track),
    path('live-board/', public.live_board),

    # ---- auth
    path('auth/register/', auth.register),
    path('auth/login/', auth.login),
    path('auth/logout/', auth.logout),
    path('auth/me/', auth.me),
    path('auth/change-password/', auth.change_password),
    path('auth/password-reset/', auth.password_reset),
    path('auth/password-reset/confirm/', auth.password_reset_confirm),

    # ---- client orders
    path('dashboard/', orders.dashboard),
    path('orders/', orders.orders_collection),
    path('orders/analyze-file/', orders.analyze_file),
    path('orders/validate-discount/', orders.validate_discount),
    path('orders/<int:order_id>/', orders.order_detail),
    path('orders/<int:order_id>/cancel/', orders.order_cancel),
    path('orders/<int:order_id>/reorder/', orders.order_reorder),
    path('orders/<int:order_id>/share/', extra.class_link_create),
    path('class/<str:code>/', extra.class_link_detail),
    path('class/<str:code>/order/', extra.class_link_order),
    path('class/<str:code>/close/', extra.class_link_close),
    path('orders/<int:order_id>/download/', orders.order_download),
    path('orders/<int:order_id>/pay/', pay.submit_payment),
    path('tools/analyze-passport/', orders.analyze_passport),
    path('tools/process-passport/', orders.process_passport),
    path('tools/process-scan/', orders.process_scan),

    # ---- payments (client)
    path('payments/', pay.payment_history),
    path('payments/merchants/', pay.merchants),
    path('payments/extract-transaction/', pay.extract_transaction),
    path('payments/methods/', pay.saved_methods),
    path('payments/methods/<int:method_id>/', pay.saved_method_detail),
    path('payments/<int:payment_id>/', pay.payment_detail),
    path('payments/<int:payment_id>/resubmit/', pay.resubmit_payment),

    # ---- notifications
    path('notifications/', misc.notifications),
    path('notifications/summary/', misc.notification_summary),
    path('notifications/read-all/', misc.notification_read_all),
    path('notifications/push/subscribe/', misc.push_subscribe),
    path('notifications/push/unsubscribe/', misc.push_unsubscribe),
    path('notifications/whatsapp/', misc.whatsapp_settings),
    path('notifications/<int:notification_id>/read/', misc.notification_read),

    # ---- referrals
    path('referrals/', misc.referral_dashboard),
    path('referrals/history/', misc.referral_history),
    path('referrals/bonuses/', misc.referral_bonuses),

    # ---- document creation service
    path('documents/', misc.documents),
    path('documents/<int:doc_id>/', misc.document_detail),
    path('documents/<int:doc_id>/action/', misc.document_action),

    # ---- staff: orders & system
    path('staff/orders/', staff.staff_orders),
    path('staff/orders/bulk-status/', staff.bulk_status),
    path('staff/orders/verify-pickup/', staff.verify_pickup),
    path('staff/orders/<int:order_id>/action/', staff.staff_order_action),
    path('staff/documents/', misc.staff_documents),
    path('staff/system/', staff.system_pause),
    path('staff/announcement/', staff.announcement),
    path('staff/agents/', staff.agents),
    path('staff/agents/<int:agent_id>/station/', staff.assign_agent_station),
    path('staff/users/', staff.users),
    path('staff/users/<int:user_id>/', staff.user_update),
    path('staff/stations/', staff.stations_admin),
    path('staff/stations/<int:station_id>/', staff.station_detail),
    path('staff/zones/', staff.zones_admin),
    path('staff/zones/<int:zone_id>/', staff.zone_detail),

    # ---- staff: payments
    path('staff/payments/', pay.admin_payments),
    path('staff/payments/bulk-approve/', pay.admin_bulk_approve),
    path('staff/payments/expire-pending/', pay.admin_expire_pending),
    path('staff/payments/stats/', pay.admin_payment_stats),
    path('staff/payments/<int:payment_id>/action/', pay.admin_payment_action),

    # ---- finance
    path('finance/dashboard/', fin.dashboard),
    path('finance/promotions/', extra.promotion_create),
    path('finance/cashup/', extra.cashup),
    path('staff/audit/', extra.audit_list),
    path('drop/join/', drop.drop_join),
    path('drop/poll/', drop.drop_poll),
    path('drop/signal/', drop.drop_signal),
    path('drop/leave/', drop.drop_leave),
    path('email/status/', mail.email_status),
    path('email/send/', mail.email_send),
    path('email/prefs/', mail.email_prefs),
    path('care/', cares.overview),
    path('care/donate/', cares.donate),
    path('care/mine/', cares.mine),
    path('care/volunteer/', cares.volunteer),
    path('care/photo/<str:kind>/<int:obj_id>/', cares.photo),
    path('client-errors/', errs.report),
    path('notifications/expo-token/', mobile.expo_token),
    path('app/version/', mobile.app_version),
    path('telegram/status/', telegram_views.status),
    path('telegram/link-code/', telegram_views.link_code),
    path('telegram/unlink/', telegram_views.unlink),
    path('telegram/test/', telegram_views.test_message),
    path('telegram/chat-code/', telegram_views.chat_code),
    path('telegram/chat-remove/', telegram_views.chat_remove),
    path('telegram/setup/', telegram_views.setup),
    path('telegram/webhook/', telegram_views.webhook),
    path('telegram/tick/', telegram_views.tick),
    path('momo/config/', views_momo.config),
    path('momo/<str:ref>/', views_momo.status),
    path('orders/<int:order_id>/pay-momo/', views_momo.pay),
    path('auth/delete-account/', mobile.delete_account),
    path('staff/client-errors/', errs.listing),
    path('staff/client-errors/<int:err_id>/', errs.action),
    path('care/admin/', cares.admin_overview),
    path('care/admin/act/', cares.admin_act),
    path('worker/whatsapp/next/', worker.whatsapp_next),
    path('worker/whatsapp/<int:msg_id>/done/', worker.whatsapp_done),
    path('worker/outbox/next/', worker.outbox_next),
    path('worker/outbox/<int:email_id>/done/', worker.outbox_done),
    path('outbox/', outbox.outbox_list),
    path('outbox/<int:email_id>/sent/', outbox.outbox_mark_sent),
    path('outbox/<int:email_id>/delete/', outbox.outbox_delete),
    path('wallet/', more.wallet_summary),
    path('wallet/topup/', more.wallet_topup),
    path('orders/<int:order_id>/pay-wallet/', more.pay_with_wallet),
    path('orders/<int:order_id>/issues/', more.order_issues),
    path('orders/<int:order_id>/invoice/', more.order_invoice),
    path('orders/wait-estimate/', more.wait_estimate),
    path('finance/topups/', more.topup_list),
    path('finance/topups/<int:topup_id>/', more.topup_action),
    path('finance/invoices/', more.invoice_list),
    path('finance/invoices/<int:invoice_id>/', more.invoice_action),
    path('finance/weekly/', more.weekly_report),
    path('finance/agents/', more.agent_performance),
    path('finance/summary/', more.summary),
    path('staff/issues/', more.issue_list),
    path('staff/issues/<int:issue_id>/', more.issue_action),
    path('finance/commission-rates/', fin.commission_rates),
    path('finance/commission-rates/<int:rate_id>/activate/', fin.commission_activate),
    path('finance/paper/', fin.paper_inventory),
    path('finance/paper/alerts/', fin.paper_alerts),
    path('finance/expenses/', fin.expenses),
    path('finance/discount-codes/', fin.discount_codes),
    path('finance/discount-codes/<int:code_id>/toggle/', fin.discount_toggle),
    path('finance/merchants/', fin.merchants),
    path('finance/earnings/', fin.earnings_admin),
    path('finance/earnings/<int:earning_id>/pay/', fin.earning_pay),
    path('finance/my-earnings/', fin.my_earnings),
    path('finance/export/', fin.export_csv),
    path('finance/reports/', fin.reports),
]

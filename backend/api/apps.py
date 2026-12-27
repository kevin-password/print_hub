from django.apps import AppConfig


class ApiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'api'

    def ready(self):
        # Every email the site sends (sign-up, password reset, orders) waits in the admin Outbox.
        from django.conf import settings
        settings.EMAIL_BACKEND = 'api.outbox.OutboxBackend'
        from . import push
        push.connect()
        from . import whatsapp
        whatsapp.connect()
        from . import expo_push
        expo_push.connect()
        from . import telegram
        telegram.connect()
        from . import alerts  # noqa: F401  (registers the low-paper alert)

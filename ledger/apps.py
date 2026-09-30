from django.apps import AppConfig
from django.db.models.signals import post_migrate


class LedgerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'ledger'

    def ready(self):
        from .admin_identity import sync_admin_account

        def _sync_admin_account(sender, using, **kwargs):
            sync_admin_account(using)

        post_migrate.connect(_sync_admin_account, sender=self)

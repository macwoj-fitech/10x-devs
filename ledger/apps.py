from django.apps import AppConfig
from django.db.models.signals import post_migrate, pre_delete


class LedgerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'ledger'

    def ready(self):
        from django.contrib.auth import get_user_model

        from .admin_identity import guard_admin_deletion, sync_admin_account

        def _sync_admin_account(sender, using, **kwargs):
            sync_admin_account(using)

        post_migrate.connect(_sync_admin_account, sender=self)
        pre_delete.connect(guard_admin_deletion, sender=get_user_model())

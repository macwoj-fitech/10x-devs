from django.apps import AppConfig
from django.db.models.signals import post_migrate, pre_delete, pre_save


class LedgerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'ledger'

    def ready(self):
        from django.contrib.auth import get_user_model

        from .admin_identity import guard_admin_deletion, guard_admin_integrity, sync_admin_account

        def _sync_admin_account(sender, using, **kwargs):
            sync_admin_account(using)

        # weak=False: this is a local closure, and post_migrate's default weak
        # reference has nothing else keeping it alive — it gets garbage collected
        # (silently, no error) before migrate emits the signal, unless pinned here.
        post_migrate.connect(_sync_admin_account, sender=self, weak=False)
        pre_delete.connect(guard_admin_deletion, sender=get_user_model())
        pre_save.connect(guard_admin_integrity, sender=get_user_model())

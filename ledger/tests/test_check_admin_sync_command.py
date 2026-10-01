from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from ledger.admin_identity import sync_admin_account

TEST_USERNAME = 'test-admin-identity'
TEST_PASSWORD = 'first-configured-password'


@override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD)
class CheckAdminSyncCommandTests(TestCase):
    def setUp(self):
        # Same baseline-row artifact as SyncAdminAccountTests/CheckAdminInSyncTests: the
        # test DB's own initial migrate already ran sync_admin_account under the real
        # local .env admin username.
        get_user_model().objects.all().delete()

    def test_succeeds_silently_when_in_sync(self):
        sync_admin_account('default')

        call_command('check_admin_sync')  # must not raise

    def test_raises_a_clean_command_error_when_drifted(self):
        User = get_user_model()
        sync_admin_account('default')  # the real admin, under TEST_USERNAME
        User.objects.create_user(username='a-saver', password='irrelevant')

        with override_settings(ADMIN_USERNAME='a-saver', ADMIN_PASSWORD=TEST_PASSWORD):
            with self.assertRaises(CommandError):
                call_command('check_admin_sync')

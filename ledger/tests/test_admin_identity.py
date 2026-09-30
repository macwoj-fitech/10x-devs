from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from ledger.admin_identity import sync_admin_account

TEST_USERNAME = 'test-admin-identity'
TEST_PASSWORD = 'first-configured-password'


@override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD)
class SyncAdminAccountTests(TestCase):
    def test_creates_account_when_absent(self):
        User = get_user_model()
        self.assertFalse(User.objects.filter(username=TEST_USERNAME).exists())

        sync_admin_account('default')

        user = User.objects.get(username=TEST_USERNAME)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password(TEST_PASSWORD))

    def test_adopts_existing_row_without_creating_a_second(self):
        User = get_user_model()
        User.objects.create_user(username=TEST_USERNAME, password=TEST_PASSWORD)

        sync_admin_account('default')

        self.assertEqual(User.objects.filter(username=TEST_USERNAME).count(), 1)

    def test_promotes_adopted_non_staff_row(self):
        User = get_user_model()
        User.objects.create_user(
            username=TEST_USERNAME,
            password=TEST_PASSWORD,
            is_staff=False,
            is_superuser=False,
            is_active=False,
        )

        sync_admin_account('default')

        user = User.objects.get(username=TEST_USERNAME)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_active)

    def test_rotates_password_when_configured_value_changes(self):
        User = get_user_model()
        sync_admin_account('default')

        with override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD='second-configured-password'):
            sync_admin_account('default')

        user = User.objects.get(username=TEST_USERNAME)
        self.assertTrue(user.check_password('second-configured-password'))
        self.assertFalse(user.check_password(TEST_PASSWORD))

    def test_leaves_stored_hash_unchanged_when_password_unchanged(self):
        User = get_user_model()
        sync_admin_account('default')
        stored_hash = User.objects.get(username=TEST_USERNAME).password

        sync_admin_account('default')

        self.assertEqual(User.objects.get(username=TEST_USERNAME).password, stored_hash)

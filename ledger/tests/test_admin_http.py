from django.contrib.auth import authenticate, get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from ledger.admin_identity import sync_admin_account
from ledger.tests.test_admin_identity import STRONG_PASSWORD, TEST_PASSWORD, TEST_USERNAME

SAVER_USERNAME = 'a-saver'
SAVER_INITIAL_PASSWORD = 'initial-password-unchanged'

# Admin templates call {% static %}; the production manifest storage raises when
# `collectstatic` has not run, which is the case in CI (staticfiles/ is gitignored).
PLAIN_STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}


@override_settings(
    ADMIN_USERNAME=TEST_USERNAME,
    ADMIN_PASSWORD=TEST_PASSWORD,
    SECURE_SSL_REDIRECT=False,
    STORAGES=PLAIN_STORAGES,
)
class AdminSaverRoutesTests(TestCase):
    def setUp(self):
        User = get_user_model()
        # Drop the baseline admin row the test DB's own migrate created under the real .env name.
        User.objects.all().delete()
        sync_admin_account('default')
        self.admin_user = User.objects.get(username=TEST_USERNAME)
        self.client.force_login(self.admin_user)
        self.saver = User.objects.create_user(
            username=SAVER_USERNAME, password=SAVER_INITIAL_PASSWORD,
        )

    def test_add_page_renders(self):
        response = self.client.get(reverse('admin:auth_user_add'))

        self.assertEqual(response.status_code, 200)

    def test_adding_a_saver_creates_an_unprivileged_account_that_can_authenticate(self):
        response = self.client.post(reverse('admin:auth_user_add'), {
            'username': 'brand-new-saver',
            'usable_password': 'true',
            'password1': STRONG_PASSWORD,
            'password2': STRONG_PASSWORD,
        })

        self.assertEqual(response.status_code, 302)
        created = get_user_model().objects.get(username='brand-new-saver')
        self.assertFalse(created.is_staff)
        self.assertFalse(created.is_superuser)
        self.assertIsNotNone(authenticate(username='brand-new-saver', password=STRONG_PASSWORD))

    def test_password_change_page_for_a_saver_is_forbidden(self):
        response = self.client.get(reverse('admin:auth_user_password_change', args=[self.saver.pk]))

        self.assertEqual(response.status_code, 403)

    def test_password_change_post_for_a_saver_is_forbidden_and_leaves_the_hash_alone(self):
        original_hash = self.saver.password

        response = self.client.post(
            reverse('admin:auth_user_password_change', args=[self.saver.pk]),
            {
                'usable_password': 'true',
                'password1': STRONG_PASSWORD,
                'password2': STRONG_PASSWORD,
            },
        )

        self.assertEqual(response.status_code, 403)
        self.saver.refresh_from_db()
        self.assertEqual(self.saver.password, original_hash)

    def test_promoting_a_saver_through_the_change_form_is_forbidden(self):
        response = self.client.post(
            reverse('admin:auth_user_change', args=[self.saver.pk]),
            {
                'username': SAVER_USERNAME,
                'is_active': 'on',
                'is_superuser': 'on',
                'is_staff': 'on',
                'last_login_0': '',
                'last_login_1': '',
                'date_joined_0': '2026-01-01',
                'date_joined_1': '00:00:00',
            },
        )

        self.assertEqual(response.status_code, 403)
        self.saver.refresh_from_db()
        self.assertFalse(self.saver.is_staff)
        self.assertFalse(self.saver.is_superuser)

    def test_a_harmless_edit_through_the_change_form_is_forbidden(self):
        # No promotion here, so only the has_change_permission override can produce the 403.
        response = self.client.post(
            reverse('admin:auth_user_change', args=[self.saver.pk]),
            {
                'username': SAVER_USERNAME,
                'first_name': 'Edited',
                'is_active': 'on',
                'last_login_0': '',
                'last_login_1': '',
                'date_joined_0': '2026-01-01',
                'date_joined_1': '00:00:00',
            },
        )

        self.assertEqual(response.status_code, 403)
        self.saver.refresh_from_db()
        self.assertEqual(self.saver.first_name, '')

    def test_changelist_lists_the_saver(self):
        response = self.client.get(reverse('admin:auth_user_changelist'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, SAVER_USERNAME)

    def test_deleting_a_saver_succeeds(self):
        response = self.client.post(
            reverse('admin:auth_user_delete', args=[self.saver.pk]), {'post': 'yes'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(get_user_model().objects.filter(pk=self.saver.pk).exists())

    def test_the_admins_own_password_page_is_still_reachable(self):
        response = self.client.get(
            reverse('admin:auth_user_password_change', args=[self.admin_user.pk]),
        )

        self.assertEqual(response.status_code, 200)

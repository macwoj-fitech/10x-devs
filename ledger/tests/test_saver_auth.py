from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.views import View

from ledger.access import SaverRequiredMixin
from ledger.admin_identity import sync_admin_account
from ledger.forms import SaverAuthenticationForm
from ledger.tests.test_admin_identity import TEST_PASSWORD, TEST_USERNAME

SAVER_USERNAME = 'a-saver'
SAVER_PASSWORD = 'initial-password-unchanged'


class _ProtectedView(SaverRequiredMixin, View):
    def get(self, request):
        return HttpResponse('ok')


@override_settings(
    ADMIN_USERNAME=TEST_USERNAME,
    ADMIN_PASSWORD=TEST_PASSWORD,
    SECURE_SSL_REDIRECT=False,
)
class SaverAccessTests(TestCase):
    def setUp(self):
        User = get_user_model()
        # Drop the baseline admin row the test DB's own migrate created under the real .env name.
        User.objects.all().delete()
        sync_admin_account('default')
        self.admin_user = User.objects.get(username=TEST_USERNAME)
        self.saver = User.objects.create_user(username=SAVER_USERNAME, password=SAVER_PASSWORD)

    def _login_form(self, username, password):
        return SaverAuthenticationForm(
            request=None, data={'username': username, 'password': password},
        )

    def test_form_accepts_a_saver(self):
        form = self._login_form(SAVER_USERNAME, SAVER_PASSWORD)

        self.assertTrue(form.is_valid())
        self.assertEqual(form.get_user(), self.saver)

    def test_form_rejects_the_admin_with_the_same_error_as_a_wrong_password(self):
        admin_form = self._login_form(TEST_USERNAME, TEST_PASSWORD)
        wrong_form = self._login_form(SAVER_USERNAME, 'not-the-password')

        self.assertFalse(admin_form.is_valid())
        self.assertFalse(wrong_form.is_valid())
        self.assertEqual(admin_form.errors.as_json(), wrong_form.errors.as_json())

    def test_form_rejecting_the_admin_leaves_last_login_unchanged(self):
        self._login_form(TEST_USERNAME, TEST_PASSWORD).is_valid()

        self.admin_user.refresh_from_db()
        self.assertIsNone(self.admin_user.last_login)

    def test_mixin_redirects_anonymous_to_login_with_next(self):
        request = RequestFactory().get('/somewhere/')
        request.user = AnonymousUser()

        response = _ProtectedView.as_view()(request)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/accounts/login/?next=/somewhere/')

    def test_mixin_lets_a_saver_through(self):
        request = RequestFactory().get('/somewhere/')
        request.user = self.saver

        response = _ProtectedView.as_view()(request)

        self.assertEqual(response.status_code, 200)

    def test_mixin_denies_the_admin(self):
        request = RequestFactory().get('/somewhere/')
        request.user = self.admin_user

        with self.assertRaises(PermissionDenied):
            _ProtectedView.as_view()(request)

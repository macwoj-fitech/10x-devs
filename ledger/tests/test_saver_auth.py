from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.views import View

from ledger.access import SaverRequiredMixin
from ledger.admin_identity import sync_admin_account
from ledger.forms import SaverAuthenticationForm
from ledger.tests.test_admin_http import SAVER_INITIAL_PASSWORD as SAVER_PASSWORD
from ledger.tests.test_admin_http import SAVER_USERNAME
from ledger.tests.test_admin_identity import TEST_PASSWORD, TEST_USERNAME


class _ProtectedView(SaverRequiredMixin, View):
    def get(self, request):
        return HttpResponse('ok')


@override_settings(
    ADMIN_USERNAME=TEST_USERNAME,
    ADMIN_PASSWORD=TEST_PASSWORD,
    SECURE_SSL_REDIRECT=False,
)
class SaverTestCase(TestCase):
    def setUp(self):
        User = get_user_model()
        # Drop the baseline admin row the test DB's own migrate created under the real .env name.
        User.objects.all().delete()
        sync_admin_account('default')
        self.admin_user = User.objects.get(username=TEST_USERNAME)
        self.saver = User.objects.create_user(username=SAVER_USERNAME, password=SAVER_PASSWORD)


class SaverAccessTests(SaverTestCase):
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


class SaverHttpTests(SaverTestCase):
    NEW_PASSWORD = 'Brand-New-Passphrase-42'

    def _sign_in(self, username, password, **extra):
        return self.client.post(
            reverse('login'), {'username': username, 'password': password, **extra},
        )

    def _change_password(self, old, new1, new2=None):
        return self.client.post(reverse('password_change'), {
            'old_password': old,
            'new_password1': new1,
            'new_password2': new1 if new2 is None else new2,
        })

    def _is_signed_in(self):
        return '_auth_user_id' in self.client.session

    def _errors(self, response):
        return response.context['form'].errors.as_json()

    def _assert_password_is(self, password):
        self.assertIsNotNone(authenticate(username=SAVER_USERNAME, password=password))

    def test_valid_credentials_sign_in_and_redirect_home(self):
        response = self._sign_in(SAVER_USERNAME, SAVER_PASSWORD)

        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)
        self.assertTrue(self._is_signed_in())

    def test_wrong_password_and_unknown_username_get_the_same_error_and_no_session(self):
        wrong = self._sign_in(SAVER_USERNAME, 'not-the-password')
        unknown = self._sign_in('no-such-saver', 'not-the-password')

        for response in (wrong, unknown):
            self.assertEqual(response.status_code, 200)
            self.assertFalse(self._is_signed_in())
        self.assertEqual(self._errors(wrong), self._errors(unknown))

    def test_admin_credentials_get_the_same_error_as_a_wrong_password(self):
        admin_attempt = self._sign_in(TEST_USERNAME, TEST_PASSWORD)
        wrong = self._sign_in(SAVER_USERNAME, 'not-the-password')

        self.assertEqual(admin_attempt.status_code, 200)
        self.assertFalse(self._is_signed_in())
        self.assertEqual(self._errors(admin_attempt), self._errors(wrong))

    def test_admin_sign_in_attempt_leaves_last_login_unchanged(self):
        self._sign_in(TEST_USERNAME, TEST_PASSWORD)

        self.admin_user.refresh_from_db()
        self.assertIsNone(self.admin_user.last_login)

    def test_a_local_next_is_honoured_after_sign_in(self):
        response = self._sign_in(SAVER_USERNAME, SAVER_PASSWORD, next=reverse('password_change'))

        self.assertRedirects(
            response, reverse('password_change'), fetch_redirect_response=False,
        )

    def test_external_next_values_are_ignored_after_sign_in(self):
        for external in ('https://evil.example/steal', '//evil.example/steal'):
            with self.subTest(next=external):
                response = self._sign_in(SAVER_USERNAME, SAVER_PASSWORD, next=external)

                self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)
                self.client.logout()

    def test_login_page_carries_next_in_a_hidden_input(self):
        target = reverse('password_change')

        response = self.client.get(reverse('login'), {'next': target})

        self.assertContains(response, f'<input type="hidden" name="next" value="{target}">')

    def test_home_redirects_anonymous_visitors_to_login(self):
        response = self.client.get(reverse('home'))

        self.assertRedirects(response, '/accounts/login/?next=/', fetch_redirect_response=False)

    def test_home_shows_the_signed_in_saver(self):
        self.client.force_login(self.saver)

        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, SAVER_USERNAME)

    def test_home_is_forbidden_to_the_admin_session(self):
        self.client.force_login(self.admin_user)

        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 403)

    def test_sign_out_rejects_get(self):
        self.client.force_login(self.saver)

        response = self.client.get(reverse('logout'))

        self.assertEqual(response.status_code, 405)
        self.assertTrue(self._is_signed_in())

    def test_sign_out_post_ends_the_session_and_lands_on_login(self):
        self.client.force_login(self.saver)

        response = self.client.post(reverse('logout'))

        self.assertRedirects(response, reverse('login'), fetch_redirect_response=False)
        self.assertFalse(self._is_signed_in())

    def test_change_password_is_a_link_styled_as_a_button(self):
        self.client.force_login(self.saver)

        content = self.client.get(reverse('home')).content.decode()

        self.assertRegex(content, rf'<a class="btn"[^>]*href="{reverse("password_change")}"')

    def test_home_offers_a_sign_out_form_posting_to_logout(self):
        self.client.force_login(self.saver)

        response = self.client.get(reverse('home'))

        self.assertContains(response, f'<form method="post" action="{reverse("logout")}">')

    def test_password_change_success_replaces_the_password_and_keeps_the_session(self):
        self.client.force_login(self.saver)

        response = self._change_password(SAVER_PASSWORD, self.NEW_PASSWORD)

        self.assertRedirects(
            response, reverse('password_change_done'), fetch_redirect_response=False,
        )
        self.assertIsNone(authenticate(username=SAVER_USERNAME, password=SAVER_PASSWORD))
        self._assert_password_is(self.NEW_PASSWORD)
        self.assertEqual(self.client.get(reverse('home')).status_code, 200)

    def test_wrong_old_password_is_rejected_and_the_password_is_kept(self):
        self.client.force_login(self.saver)

        response = self._change_password('not-the-old-one', self.NEW_PASSWORD)

        self.assertEqual(response.status_code, 200)
        self.assertIn('old_password', response.context['form'].errors)
        self._assert_password_is(SAVER_PASSWORD)

    def test_weak_new_passwords_are_rejected_and_the_password_is_kept(self):
        self.client.force_login(self.saver)
        for weak in ('short', 'password', '12345678901'):
            with self.subTest(weak=weak):
                response = self._change_password(SAVER_PASSWORD, weak)

                self.assertEqual(response.status_code, 200)
                self.assertIn('new_password2', response.context['form'].errors)
                self._assert_password_is(SAVER_PASSWORD)

    def test_mismatched_confirmation_is_rejected_and_the_password_is_kept(self):
        self.client.force_login(self.saver)

        response = self._change_password(
            SAVER_PASSWORD, self.NEW_PASSWORD, 'Something-Else-Entirely-42',
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('new_password2', response.context['form'].errors)
        self._assert_password_is(SAVER_PASSWORD)

    def test_anonymous_password_change_redirects_to_login_and_changes_nothing(self):
        response = self._change_password(SAVER_PASSWORD, self.NEW_PASSWORD)

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith('/accounts/login/'))
        self._assert_password_is(SAVER_PASSWORD)

    def test_anonymous_gets_of_the_password_pages_redirect_to_login(self):
        for name in ('password_change', 'password_change_done'):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))

                self.assertEqual(response.status_code, 302)
                self.assertTrue(response['Location'].startswith('/accounts/login/'))

    def test_password_change_page_shows_the_password_rules_up_front(self):
        self.client.force_login(self.saver)

        response = self.client.get(reverse('password_change'))

        self.assertContains(response, 'at least 8 characters')

    def test_password_pages_offer_a_back_to_goals_button(self):
        self.client.force_login(self.saver)
        for name in ('password_change', 'password_change_done'):
            with self.subTest(page=name):
                self.assertRegex(
                    self.client.get(reverse(name)).content.decode(),
                    r'<a class="btn"[^>]*href="[^"]*"[^>]*>Back to goals</a>',
                )

    def test_sign_in_and_password_pages_use_the_ocean_breeze_components(self):
        self.client.force_login(self.saver)
        password_page = self.client.get(reverse('password_change'))
        self.client.logout()
        login_page = self.client.get(reverse('login'))
        for response in (login_page, password_page):
            with self.subTest(page=response.request['PATH_INFO']):
                self.assertContains(response, 'class="page-header"')
                self.assertContains(response, 'class="card"')
                self.assertContains(response, 'class="field"')
                self.assertRegex(response.content.decode(), r'<button[^>]*class="btn"')

    def test_saver_pages_are_not_cacheable(self):
        self.client.force_login(self.saver)
        for name in ('home', 'password_change', 'password_change_done'):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))

                self.assertIn('no-store', response['Cache-Control'])

    def test_every_form_carries_a_csrf_token(self):
        self.client.force_login(self.saver)
        for name in ('home', 'password_change'):
            with self.subTest(page=name):
                self.assertContains(self.client.get(reverse(name)), 'csrfmiddlewaretoken')
        self.client.logout()
        self.assertContains(self.client.get(reverse('login')), 'csrfmiddlewaretoken')

    def test_sign_in_post_without_a_csrf_token_is_rejected(self):
        strict = Client(enforce_csrf_checks=True)

        response = strict.post(
            reverse('login'), {'username': SAVER_USERNAME, 'password': SAVER_PASSWORD},
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_session_is_forbidden_from_password_change_and_keeps_its_password(self):
        self.client.force_login(self.admin_user)

        self.assertEqual(self.client.get(reverse('password_change')).status_code, 403)
        self.assertEqual(self.client.get(reverse('password_change_done')).status_code, 403)
        response = self._change_password(TEST_PASSWORD, self.NEW_PASSWORD)

        self.assertEqual(response.status_code, 403)
        self.admin_user.refresh_from_db()
        self.assertTrue(self.admin_user.check_password(TEST_PASSWORD))

    def test_login_page_renders_the_project_template(self):
        response = self.client.get(reverse('login'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'ledger/auth/login.html')
        self.assertTemplateUsed(response, 'ledger/base.html')
        self.assertTemplateNotUsed(response, 'admin/base_site.html')

    def test_saver_pages_render_project_templates_not_admin_chrome(self):
        self.client.force_login(self.saver)
        cases = [
            ('home', 'ledger/home.html'),
            ('password_change', 'ledger/auth/password_change.html'),
            ('password_change_done', 'ledger/auth/password_change_done.html'),
        ]
        for name, template in cases:
            with self.subTest(page=name):
                response = self.client.get(reverse(name))

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, 'ledger/base.html')
                self.assertTemplateUsed(response, template)
                self.assertTemplateNotUsed(response, 'admin/base_site.html')

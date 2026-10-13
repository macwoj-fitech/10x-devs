from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse

from ledger.admin_identity import sync_admin_account
from ledger.goals import create_goal
from ledger.models import Goal, Transaction
from ledger.tests.test_admin_http import SAVER_INITIAL_PASSWORD as SAVER_PASSWORD
from ledger.tests.test_admin_http import SAVER_USERNAME
from ledger.tests.test_admin_identity import TEST_PASSWORD, TEST_USERNAME

User = get_user_model()

OTHER_SAVER_USERNAME = 'other-saver'


@override_settings(
    ADMIN_USERNAME=TEST_USERNAME,
    ADMIN_PASSWORD=TEST_PASSWORD,
    SECURE_SSL_REDIRECT=False,
)
class GoalIsolationTests(TestCase):
    def setUp(self):
        User.objects.all().delete()
        sync_admin_account('default')
        self.admin_user = User.objects.get(username=TEST_USERNAME)
        self.saver = User.objects.create_user(username=SAVER_USERNAME, password=SAVER_PASSWORD)
        self.other_saver = User.objects.create_user(
            username=OTHER_SAVER_USERNAME, password=SAVER_PASSWORD,
        )

    def _post(self, name, starting_amount=''):
        return self.client.post(
            reverse('home'), {'name': name, 'starting_amount': starting_amount},
        )

    def test_another_saver_home_does_not_show_a_goal_name_balance_or_total(self):
        create_goal(self.saver, 'Secret Fund', 98765)
        self.client.force_login(self.other_saver)

        response = self.client.get(reverse('home'))

        self.assertContains(response, 'You have no goals yet.')
        self.assertContains(response, 'Total: 0.00')
        self.assertNotContains(response, 'Secret Fund')
        self.assertNotContains(response, '987.65')

    def test_another_saver_total_counts_only_their_own_goals(self):
        create_goal(self.saver, 'Secret Fund', 98765)
        create_goal(self.other_saver, 'Mine', 500)
        self.client.force_login(self.other_saver)

        response = self.client.get(reverse('home'))

        self.assertContains(response, 'Total: 5.00')
        self.assertNotContains(response, 'Secret Fund')
        self.assertNotContains(response, '987.65')

    def test_the_protected_admin_is_forbidden_from_home_on_get_and_post(self):
        self.client.force_login(self.admin_user)

        self.assertEqual(self.client.get(reverse('home')).status_code, 403)
        response = self._post('Admin Goal', '5')

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Goal.objects.exists())

    def test_anonymous_get_and_post_home_redirect_to_login_and_create_nothing(self):
        login_redirect = f'{reverse("login")}?next={reverse("home")}'

        get_response = self.client.get(reverse('home'))
        post_response = self._post('Anonymous Goal', '5')

        self.assertRedirects(get_response, login_redirect, fetch_redirect_response=False)
        self.assertRedirects(post_response, login_redirect, fetch_redirect_response=False)
        self.assertFalse(Goal.objects.exists())

    def test_goal_and_transaction_are_not_registered_in_the_built_in_admin(self):
        self.assertFalse(admin.site.is_registered(Goal))
        self.assertFalse(admin.site.is_registered(Transaction))

    def test_group_is_not_registered_in_the_built_in_admin(self):
        self.assertFalse(admin.site.is_registered(Group))

    def test_goal_and_transaction_admin_pages_are_404_even_for_the_admin(self):
        self.client.force_login(self.admin_user)

        for path in ('/admin/ledger/goal/', '/admin/ledger/transaction/'):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

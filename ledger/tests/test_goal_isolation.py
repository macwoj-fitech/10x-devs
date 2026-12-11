from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse

from ledger.admin_identity import sync_admin_account
from ledger.goals import goals_with_balances
from ledger.models import Goal, Transaction
from ledger.tests.support import create_goal, make_place, time_fields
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

    def _post(self, name):
        return self.client.post(
            reverse('goal_place_create'), {'name': name, **time_fields(field='created_at')},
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

    def _post_movement_for_another_savers_goal(self, action, amount):
        create_goal(self.saver, 'Mine', 500)
        their_goal = create_goal(self.other_saver, 'Their Fund', 1000)
        transactions_before = Transaction.objects.count()
        self.client.force_login(self.saver)

        response = self.client.post(reverse('movements'), {
            'goal': their_goal.pk,
            'action': action,
            'amount': amount,
            'place': make_place(self.saver, 'Bank').pk,
            **time_fields(),
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn('goal', response.context['movements_form'].errors)
        self.assertEqual(Transaction.objects.count(), transactions_before)
        self.assertEqual(
            {goal.name: goal.balance_minor for goal in goals_with_balances(self.other_saver)},
            {'Their Fund': 1000},
        )

    def test_a_deposit_posted_for_another_savers_goal_writes_nothing(self):
        self._post_movement_for_another_savers_goal('deposit', '9.00')

    def test_a_withdrawal_posted_for_another_savers_goal_writes_nothing(self):
        # 4.00 is within the other saver's 10.00 balance, so only ownership can stop it.
        self._post_movement_for_another_savers_goal('withdrawal', '4.00')

    def test_the_protected_admin_is_forbidden_from_home_and_goal_creation(self):
        self.client.force_login(self.admin_user)

        self.assertEqual(self.client.get(reverse('home')).status_code, 403)
        self.assertEqual(self.client.get(reverse('goal_place_create')).status_code, 403)
        response = self._post('Admin Goal')

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Goal.objects.exists())

    def test_the_protected_admin_is_forbidden_from_the_places_pages(self):
        place = make_place(self.saver, 'Bank')
        self.client.force_login(self.admin_user)

        for name, args in (
            ('places_lookup', []),
            ('place_retire', [place.pk]),
            ('place_reactivate', [place.pk]),
        ):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 403)

    def test_anonymous_requests_to_home_and_goal_creation_redirect_to_login(self):
        for name in ('home', 'goal_place_create'):
            with self.subTest(page=name):
                login_redirect = f'{reverse("login")}?next={reverse(name)}'

                self.assertRedirects(
                    self.client.get(reverse(name)), login_redirect, fetch_redirect_response=False,
                )

        self.assertRedirects(
            self._post('Anonymous Goal'),
            f'{reverse("login")}?next={reverse("goal_place_create")}',
            fetch_redirect_response=False,
        )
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

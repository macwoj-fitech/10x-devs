from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from ledger.admin_identity import sync_admin_account
from ledger.goals import (
    GoalNotEmpty,
    GoalNotFound,
    apply_movements,
    create_goal,
    delete_goal,
    goal_for_deletion,
)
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
class GoalDeletionTests(TestCase):
    def setUp(self):
        User.objects.all().delete()
        sync_admin_account('default')
        self.admin_user = User.objects.get(username=TEST_USERNAME)
        self.saver = User.objects.create_user(username=SAVER_USERNAME, password=SAVER_PASSWORD)
        self.other_saver = User.objects.create_user(
            username=OTHER_SAVER_USERNAME, password=SAVER_PASSWORD,
        )

    def _url(self, goal_pk):
        return reverse('goal_delete', args=[goal_pk])

    def _zero_balance_goal_with_history(self, saver, name, starting_minor):
        goal = create_goal(saver, name, starting_minor)
        apply_movements(saver, deposits={}, withdrawals={goal.pk: starting_minor})
        return goal

    def test_service_deletes_zero_balance_goal_without_history(self):
        goal = create_goal(self.saver, 'Empty', 0)

        removed = delete_goal(self.saver, goal.pk)

        self.assertEqual(removed, 0)
        self.assertFalse(Goal.objects.filter(pk=goal.pk).exists())

    def test_service_removes_goal_and_its_transactions_and_leaves_other_goals(self):
        goal = self._zero_balance_goal_with_history(self.saver, 'Trip', 5000)
        other = create_goal(self.saver, 'Keep', 1234)
        other_txn_count = Transaction.objects.filter(goal=other).count()

        removed = delete_goal(self.saver, goal.pk)

        self.assertEqual(removed, 2)
        self.assertFalse(Goal.objects.filter(pk=goal.pk).exists())
        self.assertFalse(Transaction.objects.filter(goal_id=goal.pk).exists())
        self.assertTrue(Goal.objects.filter(pk=other.pk).exists())
        self.assertEqual(Transaction.objects.filter(goal=other).count(), other_txn_count)

    def test_service_refuses_non_zero_goal_and_reports_balance(self):
        goal = create_goal(self.saver, 'Savings', 1500)

        with self.assertRaises(GoalNotEmpty) as ctx:
            delete_goal(self.saver, goal.pk)

        self.assertEqual(ctx.exception.balance_minor, 1500)
        self.assertTrue(Goal.objects.filter(pk=goal.pk).exists())
        self.assertEqual(Transaction.objects.filter(goal=goal).count(), 1)

    def test_service_raises_not_found_for_another_savers_goal(self):
        goal = create_goal(self.other_saver, 'Theirs', 0)

        with self.assertRaises(GoalNotFound):
            delete_goal(self.saver, goal.pk)

        self.assertTrue(Goal.objects.filter(pk=goal.pk).exists())

    def test_service_failure_inside_delete_rolls_back_transactions(self):
        goal = self._zero_balance_goal_with_history(self.saver, 'Fragile', 700)
        txn_count = Transaction.objects.filter(goal=goal).count()

        with patch.object(Goal, 'delete', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                delete_goal(self.saver, goal.pk)

        self.assertTrue(Goal.objects.filter(pk=goal.pk).exists())
        self.assertEqual(Transaction.objects.filter(goal=goal).count(), txn_count)

    def test_goal_for_deletion_returns_balance_and_count_for_owner_only(self):
        goal = create_goal(self.saver, 'Visible', 2500)

        found = goal_for_deletion(self.saver, goal.pk)
        hidden = goal_for_deletion(self.other_saver, goal.pk)

        self.assertIsNotNone(found)
        fetched, balance_minor, transaction_count = found
        self.assertEqual(fetched.pk, goal.pk)
        self.assertEqual(balance_minor, 2500)
        self.assertEqual(transaction_count, 1)
        self.assertIsNone(hidden)

    def test_get_shows_name_and_transaction_count_and_deletes_nothing(self):
        goal = self._zero_balance_goal_with_history(self.saver, 'Holiday', 900)
        self.client.force_login(self.saver)

        response = self.client.get(self._url(goal.pk))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Holiday')
        self.assertContains(response, '2 transactions')
        self.assertContains(response, 'Delete')
        self.assertContains(response, 'Back to goals')
        self.assertContains(response, f'href="{reverse("home")}"')

        self.assertTrue(Goal.objects.filter(pk=goal.pk).exists())
        self.assertEqual(Transaction.objects.filter(goal=goal).count(), 2)

    def test_post_deletes_zero_balance_goal_and_redirects_home(self):
        goal = self._zero_balance_goal_with_history(self.saver, 'Done', 300)
        self.client.force_login(self.saver)

        response = self.client.post(self._url(goal.pk))

        self.assertRedirects(response, reverse('home'))
        self.assertFalse(Goal.objects.filter(pk=goal.pk).exists())
        self.assertFalse(Transaction.objects.filter(goal_id=goal.pk).exists())

    def test_post_on_non_zero_goal_refuses_and_keeps_everything(self):
        goal = create_goal(self.saver, 'Still funded', 4200)
        self.client.force_login(self.saver)

        response = self.client.post(self._url(goal.pk))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Only goals with a zero balance can be deleted')
        self.assertNotContains(response, 'It cannot be undone')
        self.assertTrue(Goal.objects.filter(pk=goal.pk).exists())
        self.assertEqual(Transaction.objects.filter(goal=goal).count(), 1)

    def test_get_on_non_zero_goal_shows_refusal_without_delete_button(self):
        goal = create_goal(self.saver, 'Funded', 4200)
        self.client.force_login(self.saver)

        response = self.client.get(self._url(goal.pk))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Only goals with a zero balance can be deleted')
        self.assertNotContains(response, '<button type="submit">Delete</button>')
        self.assertNotContains(response, 'It cannot be undone')

    def test_missing_goal_returns_404_for_get_and_post(self):
        self.client.force_login(self.saver)

        self.assertEqual(self.client.get(self._url(999999)).status_code, 404)
        self.assertEqual(self.client.post(self._url(999999)).status_code, 404)

    def test_another_savers_goal_returns_404_and_writes_nothing(self):
        goal = create_goal(self.other_saver, 'Their zero', 0)
        self.client.force_login(self.saver)

        self.assertEqual(self.client.get(self._url(goal.pk)).status_code, 404)
        self.assertEqual(self.client.post(self._url(goal.pk)).status_code, 404)
        self.assertTrue(Goal.objects.filter(pk=goal.pk).exists())

    def test_deleted_goal_name_can_be_created_again(self):
        goal = self._zero_balance_goal_with_history(self.saver, 'Reuse', 100)
        delete_goal(self.saver, goal.pk)

        recreated = create_goal(self.saver, 'Reuse', 0)

        self.assertTrue(Goal.objects.filter(pk=recreated.pk, name='Reuse').exists())

    def test_protected_admin_gets_403_on_get_and_post(self):
        goal = create_goal(self.saver, 'Not admin', 0)
        self.client.force_login(self.admin_user)

        self.assertEqual(self.client.get(self._url(goal.pk)).status_code, 403)
        self.assertEqual(self.client.post(self._url(goal.pk)).status_code, 403)
        self.assertTrue(Goal.objects.filter(pk=goal.pk).exists())

    def test_anonymous_get_and_post_redirect_to_login(self):
        goal = create_goal(self.saver, 'Anon', 0)

        for response in (self.client.get(self._url(goal.pk)), self.client.post(self._url(goal.pk))):
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse('login'), response['Location'])
        self.assertTrue(Goal.objects.filter(pk=goal.pk).exists())

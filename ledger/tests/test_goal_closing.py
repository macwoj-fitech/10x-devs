from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from ledger.accounts import delete_saver_account
from ledger.goals import (
    GoalNotEmpty,
    GoalNotFound,
    MovementRejected,
    apply_fee,
    apply_interest,
    apply_movements,
    close_goal,
    create_goal,
    goals_with_balances,
)
from ledger.models import Goal, Transaction

User = get_user_model()

TODAY = date(2026, 11, 30)


class CloseGoalTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='close-saver', password='unused')
        self.other = User.objects.create_user(username='close-other', password='unused')

    def _funded_then_emptied(self, name, amount_minor):
        goal = create_goal(self.saver, name, amount_minor)
        apply_movements(self.saver, deposits={}, withdrawals={goal.pk: amount_minor})
        return goal

    def test_closes_zero_balance_goal_without_history(self):
        goal = create_goal(self.saver, 'Empty', 0)

        closed = close_goal(self.saver, goal.pk)

        closed.refresh_from_db()
        self.assertIsNotNone(closed.closed_at)
        self.assertTrue(closed.name.startswith('Empty (closed on '))

    def test_keeps_transactions_of_closed_goal(self):
        goal = self._funded_then_emptied('Trip', 5000)
        self.assertEqual(Transaction.objects.filter(goal=goal).count(), 2)

        close_goal(self.saver, goal.pk)

        self.assertTrue(Goal.objects.filter(pk=goal.pk).exists())
        self.assertEqual(Transaction.objects.filter(goal=goal).count(), 2)

    def test_renamed_name_contains_original_name_and_utc_date(self):
        goal = create_goal(self.saver, 'Holiday', 0)

        with patch('django.utils.timezone.localdate', return_value=TODAY):
            closed = close_goal(self.saver, goal.pk)

        self.assertEqual(closed.name, 'Holiday (closed on 2026-11-30)')

    def test_non_zero_goal_is_refused_and_unchanged(self):
        goal = create_goal(self.saver, 'Savings', 1500)

        with self.assertRaises(GoalNotEmpty) as ctx:
            close_goal(self.saver, goal.pk)

        self.assertEqual(ctx.exception.balance_minor, 1500)
        goal.refresh_from_db()
        self.assertIsNone(goal.closed_at)
        self.assertEqual(goal.name, 'Savings')

    def test_missing_other_savers_and_already_closed_goals_are_not_found(self):
        theirs = create_goal(self.other, 'Theirs', 0)
        mine = create_goal(self.saver, 'Mine', 0)
        close_goal(self.saver, mine.pk)

        with self.assertRaises(GoalNotFound):
            close_goal(self.saver, 999999)
        with self.assertRaises(GoalNotFound):
            close_goal(self.saver, theirs.pk)
        with self.assertRaises(GoalNotFound):
            close_goal(self.saver, mine.pk)

    def test_same_day_collision_gets_a_counter(self):
        with patch('django.utils.timezone.localdate', return_value=TODAY):
            first = create_goal(self.saver, 'Trip', 0)
            close_goal(self.saver, first.pk)
            second = create_goal(self.saver, 'Trip', 0)
            closed = close_goal(self.saver, second.pk)

        self.assertEqual(closed.name, 'Trip (closed on 2026-11-30) (2)')

    def test_closing_frees_the_original_name_for_create_goal(self):
        goal = create_goal(self.saver, 'Reuse', 0)
        close_goal(self.saver, goal.pk)

        recreated = create_goal(self.saver, 'Reuse', 0)

        self.assertEqual(recreated.name, 'Reuse')

    def test_hundred_character_name_closes_without_error(self):
        long_name = 'x' * 100
        goal = create_goal(self.saver, long_name, 0)

        closed = close_goal(self.saver, goal.pk)

        self.assertTrue(closed.name.startswith(long_name + ' (closed on '))

    def test_closed_goal_is_excluded_from_balances_listing(self):
        active = create_goal(self.saver, 'Active', 100)
        closed = create_goal(self.saver, 'Closing', 0)
        close_goal(self.saver, closed.pk)

        listed = [goal.pk for goal in goals_with_balances(self.saver)]

        self.assertEqual(listed, [active.pk])

    def test_deposit_and_withdrawal_to_closed_goal_are_unknown(self):
        goal = create_goal(self.saver, 'Gone', 0)
        close_goal(self.saver, goal.pk)
        before = Transaction.objects.count()

        with self.assertRaises(MovementRejected) as deposit:
            apply_movements(self.saver, deposits={goal.pk: 100}, withdrawals={})
        with self.assertRaises(MovementRejected) as withdrawal:
            apply_movements(self.saver, deposits={}, withdrawals={goal.pk: 100})

        self.assertEqual(deposit.exception.errors, {goal.pk: 'Unknown goal.'})
        self.assertEqual(withdrawal.exception.errors, {goal.pk: 'Unknown goal.'})
        self.assertEqual(Transaction.objects.count(), before)

    def test_interest_split_skips_closed_goal_and_sums_exactly(self):
        first = create_goal(self.saver, 'First', 1000)
        second = create_goal(self.saver, 'Second', 2000)
        closed = create_goal(self.saver, 'Closing', 0)
        close_goal(self.saver, closed.pk)

        entry_id = apply_interest(self.saver, 300)

        rows = dict(
            Transaction.objects.filter(entry_id=entry_id).values_list('goal_id', 'amount_minor'),
        )
        self.assertEqual(rows, {first.pk: 100, second.pk: 200})

    def test_fee_split_skips_closed_goal_and_sums_exactly(self):
        first = create_goal(self.saver, 'First', 1000)
        second = create_goal(self.saver, 'Second', 2000)
        closed = create_goal(self.saver, 'Closing', 0)
        close_goal(self.saver, closed.pk)

        entry_id = apply_fee(self.saver, 300)

        rows = dict(
            Transaction.objects.filter(entry_id=entry_id).values_list('goal_id', 'amount_minor'),
        )
        self.assertEqual(rows, {first.pk: -100, second.pk: -200})

    def test_closed_goal_is_removed_with_its_saver(self):
        goal = self._funded_then_emptied('Old', 700)
        close_goal(self.saver, goal.pk)

        delete_saver_account(self.saver)

        self.assertFalse(Goal.objects.filter(pk=goal.pk).exists())
        self.assertFalse(Transaction.objects.filter(goal_id=goal.pk).exists())

    def test_failed_rename_write_leaves_goal_open(self):
        goal = create_goal(self.saver, 'Fragile', 0)

        with patch.object(Goal, 'save', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                close_goal(self.saver, goal.pk)

        goal.refresh_from_db()
        self.assertIsNone(goal.closed_at)
        self.assertEqual(goal.name, 'Fragile')

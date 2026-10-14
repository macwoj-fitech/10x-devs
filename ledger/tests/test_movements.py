from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from ledger.goals import MovementRejected, apply_movements, create_goal, goals_with_balances
from ledger.models import Transaction

User = get_user_model()


class ApplyMovementsTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='move-saver', password='unused')
        self.other = User.objects.create_user(username='move-other', password='unused')
        self.goal = create_goal(self.saver, 'Holiday', 1000)
        self.empty = create_goal(self.saver, 'Empty', 0)

    def amounts_of(self, goal):
        return Transaction.objects.filter(goal=goal).values_list(
            'amount_minor', flat=True,
        )

    def total_of(self, goal):
        return sum(self.amounts_of(goal))

    def test_withdrawal_equal_to_balance_is_accepted(self):
        apply_movements(self.saver, {}, {self.goal.pk: 1000})

        self.assertEqual(self.total_of(self.goal), 0)

    def test_withdrawal_one_minor_unit_over_balance_is_rejected(self):
        with self.assertRaises(MovementRejected) as ctx:
            apply_movements(self.saver, {}, {self.goal.pk: 1001})

        self.assertEqual(
            ctx.exception.errors,
            {self.goal.pk: "Withdrawal exceeds the goal's balance."},
        )
        self.assertEqual(self.total_of(self.goal), 1000)

    def test_withdrawal_from_zero_balance_goal_is_rejected(self):
        with self.assertRaises(MovementRejected) as ctx:
            apply_movements(self.saver, {}, {self.empty.pk: 1})

        self.assertIn(self.empty.pk, ctx.exception.errors)
        self.assertEqual(Transaction.objects.filter(goal=self.empty).count(), 0)

    def test_deposit_in_same_batch_does_not_raise_withdrawal_cap(self):
        with self.assertRaises(MovementRejected):
            apply_movements(
                self.saver,
                {self.empty.pk: 100},
                {self.empty.pk: 100},
            )

        self.assertEqual(Transaction.objects.filter(goal=self.empty).count(), 0)

    def test_withdrawal_is_checked_against_pre_batch_balance(self):
        apply_movements(
            self.saver,
            {self.goal.pk: 500},
            {self.goal.pk: 1000},
        )
        self.assertEqual(self.total_of(self.goal), 500)

        with self.assertRaises(MovementRejected):
            apply_movements(
                self.saver,
                {self.goal.pk: 500},
                {self.goal.pk: 1000},
            )

        self.assertEqual(self.total_of(self.goal), 500)

    def test_valid_batch_writes_signed_rows(self):
        apply_movements(
            self.saver,
            {self.empty.pk: 300},
            {self.goal.pk: 250},
        )

        self.assertEqual(list(self.amounts_of(self.empty)), [300])
        self.assertEqual(sorted(self.amounts_of(self.goal)), [-250, 1000])
        self.assertEqual(self.total_of(self.goal), 750)

    def test_invalid_row_writes_no_rows_from_batch(self):
        with self.assertRaises(MovementRejected) as ctx:
            apply_movements(
                self.saver,
                {self.empty.pk: 50},
                {self.goal.pk: 5000},
            )

        self.assertEqual(list(ctx.exception.errors), [self.goal.pk])
        self.assertEqual(Transaction.objects.filter(goal=self.empty).count(), 0)
        self.assertEqual(self.total_of(self.goal), 1000)

    def test_goal_of_another_saver_is_unknown_and_writes_nothing(self):
        foreign = create_goal(self.other, 'Foreign', 500)

        with self.assertRaises(MovementRejected) as ctx:
            apply_movements(
                self.saver,
                {self.empty.pk: 10},
                {foreign.pk: 100},
            )

        self.assertEqual(ctx.exception.errors, {foreign.pk: 'Unknown goal.'})
        self.assertEqual(Transaction.objects.filter(goal=self.empty).count(), 0)
        self.assertEqual(self.total_of(foreign), 500)

    def test_non_positive_amount_is_rejected(self):
        with self.assertRaises(MovementRejected) as ctx:
            apply_movements(self.saver, {self.goal.pk: 0}, {})

        self.assertEqual(ctx.exception.errors, {self.goal.pk: 'Amount must be positive.'})
        self.assertEqual(Transaction.objects.filter(goal=self.goal).count(), 1)

    def test_stale_balance_is_rejected(self):
        balance_seen_by_form = goals_with_balances(self.saver)[0].balance_minor
        self.assertEqual(balance_seen_by_form, 1000)

        Transaction.objects.create(
            goal=self.goal, kind=Transaction.Kind.WITHDRAWAL, amount_minor=-600,
        )

        with self.assertRaises(MovementRejected):
            apply_movements(self.saver, {}, {self.goal.pk: balance_seen_by_form})

        self.assertEqual(self.total_of(self.goal), 400)

    def test_goal_row_is_locked_before_balance_is_summed(self):
        with CaptureQueriesContext(connection) as queries:
            apply_movements(self.saver, {}, {self.goal.pk: 100})

        statements = [q['sql'] for q in queries.captured_queries]
        lock_index = next(
            i for i, sql in enumerate(statements)
            if 'FOR UPDATE' in sql and 'ledger_goal' in sql
        )
        sum_index = next(
            i for i, sql in enumerate(statements)
            if 'SUM(' in sql and 'ledger_transaction' in sql
        )
        self.assertLess(lock_index, sum_index)

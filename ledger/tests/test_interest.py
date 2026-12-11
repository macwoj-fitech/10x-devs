from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from ledger import goals
from ledger.goals import EntryTimeTooEarly, InterestRejected
from ledger.models import Transaction
from ledger.tests.support import (
    apply_interest,
    apply_movements,
    create_goal,
    fixture_now,
    make_place,
)

User = get_user_model()


class ApplyInterestTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='interest-saver', password='unused')
        self.other = User.objects.create_user(username='interest-other', password='unused')
        self.first = create_goal(self.saver, 'First', 1000)
        self.second = create_goal(self.saver, 'Second', 2000)
        self.third = create_goal(self.saver, 'Third', 3000)

    def total_of(self, goal):
        return sum(Transaction.objects.filter(goal=goal).values_list('amount_minor', flat=True))

    def interest_rows(self):
        return Transaction.objects.filter(kind=Transaction.Kind.INTEREST)

    def entry_total(self, entry_id):
        return sum(self.interest_rows().filter(entry_id=entry_id).values_list(
            'amount_minor', flat=True,
        ))

    def test_shares_sum_exactly_to_the_entered_amount(self):
        apply_interest(self.saver, 100)

        shares = sorted(self.interest_rows().values_list('amount_minor', flat=True))
        self.assertEqual(sum(shares), 100)

    def test_each_goal_receives_its_proportional_share_with_leftover_to_largest(self):
        # Balances 1000:2000:3000 of 6000 give floors 16, 33, 50 (sum 99); the leftover 1
        # goes to the largest balance, the third goal.
        apply_interest(self.saver, 100)

        self.assertEqual(self.total_of(self.first), 1000 + 16)
        self.assertEqual(self.total_of(self.second), 2000 + 33)
        self.assertEqual(self.total_of(self.third), 3000 + 51)

    def test_zero_share_goal_gets_no_row(self):
        empty = create_goal(self.saver, 'Empty', 0)

        apply_interest(self.saver, 100)

        self.assertFalse(self.interest_rows().filter(goal=empty).exists())

    def test_tie_for_largest_gives_the_leftover_to_the_first_created_goal(self):
        tie_saver = User.objects.create_user(username='tie-saver', password='unused')
        first = create_goal(tie_saver, 'Tie first', 100)
        second = create_goal(tie_saver, 'Tie second', 100)

        entry_id = apply_interest(tie_saver, 5)

        # Floors are 2 and 2, so the leftover 1 goes to the earlier-created goal.
        self.assertEqual(self.total_of(first), 100 + 3)
        self.assertEqual(self.total_of(second), 100 + 2)
        self.assertEqual(self.entry_total(entry_id), 5)

    def test_zero_balance_goal_between_funded_goals_gets_no_row_and_exact_sum(self):
        between_saver = User.objects.create_user(username='between-saver', password='unused')
        funded_low = create_goal(between_saver, 'Low', 100)
        empty = create_goal(between_saver, 'Empty', 0)
        funded_high = create_goal(between_saver, 'High', 300)

        entry_id = apply_interest(between_saver, 40)

        self.assertFalse(self.interest_rows().filter(goal=empty).exists())
        self.assertEqual(self.total_of(funded_low), 100 + 10)
        self.assertEqual(self.total_of(funded_high), 300 + 30)
        self.assertEqual(self.entry_total(entry_id), 40)

    def test_split_uses_balances_at_entry_time_including_earlier_deposits(self):
        goal_a = create_goal(self.other, 'A', 100)
        goal_b = create_goal(self.other, 'B', 0)
        apply_interest(self.other, 50)
        self.assertEqual(self.total_of(goal_a), 150)
        self.assertEqual(self.total_of(goal_b), 0)

        apply_movements(self.other, {goal_b.pk: 300}, {})
        apply_interest(self.other, 40)

        # Balances now 150:300 of 450: floors 13 and 26, leftover 1 to the larger balance.
        self.assertEqual(self.total_of(goal_a), 150 + 13)
        self.assertEqual(self.total_of(goal_b), 300 + 27)

    def test_all_zero_balances_are_rejected_with_no_rows(self):
        zero_saver = User.objects.create_user(username='zero-saver', password='unused')
        create_goal(zero_saver, 'Empty', 0)

        with self.assertRaises(InterestRejected):
            apply_interest(zero_saver, 100)

        self.assertFalse(Transaction.objects.filter(goal__saver=zero_saver).exists())

    def test_saver_with_no_goals_is_rejected(self):
        loner = User.objects.create_user(username='loner', password='unused')

        with self.assertRaises(InterestRejected):
            apply_interest(loner, 100)

    def test_zero_or_negative_amount_is_rejected_with_no_rows(self):
        for amount in (0, -1):
            with self.subTest(amount=amount), self.assertRaises(InterestRejected):
                apply_interest(self.saver, amount)

        self.assertFalse(self.interest_rows().exists())

    def test_each_entry_shares_one_entry_id_and_entries_differ(self):
        first_entry = apply_interest(self.saver, 100)
        second_entry = apply_interest(self.saver, 60)

        self.assertNotEqual(first_entry, second_entry)
        self.assertEqual(self.entry_total(first_entry), 100)
        self.assertEqual(self.entry_total(second_entry), 60)

    def test_failed_write_leaves_no_partial_rows_or_changed_balances(self):
        before = {goal.pk: self.total_of(goal) for goal in (self.first, self.second, self.third)}

        with mock.patch.object(
            Transaction.objects, 'bulk_create', side_effect=IntegrityError('forced'),
        ), self.assertRaises(IntegrityError):
            apply_interest(self.saver, 100)

        self.assertFalse(self.interest_rows().exists())
        for goal in (self.first, self.second, self.third):
            self.assertEqual(self.total_of(goal), before[goal.pk])

    def test_goal_row_is_locked_before_balance_is_summed(self):
        with CaptureQueriesContext(connection) as queries:
            apply_interest(self.saver, 100)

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


class PlacedInterestTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='placed-interest', password='unused')
        self.bank = make_place(self.saver, 'Bank')
        self.cash = make_place(self.saver, 'Cash')
        self.spare = make_place(self.saver, 'Spare')
        self.in_bank = create_goal(self.saver, 'In bank', 1000, place=self.bank)
        self.in_cash = create_goal(self.saver, 'In cash', 3000, place=self.cash)

    def test_interest_at_a_place_reaches_only_the_goals_holding_money_there(self):
        goals.apply_interest(self.saver, self.bank.pk, 100, fixture_now())

        self.assertEqual(
            sum(Transaction.objects.filter(goal=self.in_bank, kind=Transaction.Kind.INTEREST)
                .values_list('amount_minor', flat=True)),
            100,
        )
        self.assertFalse(
            Transaction.objects.filter(goal=self.in_cash, kind=Transaction.Kind.INTEREST).exists(),
        )

    def test_a_goal_in_two_places_is_weighted_by_its_balance_in_the_chosen_place(self):
        both = create_goal(self.saver, 'Both', 300, place=self.bank)
        goals.apply_movements(
            self.saver, {both.pk: goals.Movement(self.cash.pk, 2000)}, {},
            fixture_now(),
        )

        goals.apply_interest(self.saver, self.bank.pk, 100, fixture_now())

        share = Transaction.objects.get(goal=both, kind=Transaction.Kind.INTEREST).amount_minor
        self.assertEqual(share, 23)

    def test_interest_at_a_place_with_no_money_is_rejected(self):
        with self.assertRaises(InterestRejected) as rejected:
            goals.apply_interest(self.saver, self.spare.pk, 100, fixture_now())

        self.assertEqual(
            str(rejected.exception), 'No goal has a balance in this place to receive interest.',
        )
        self.assertFalse(Transaction.objects.filter(kind=Transaction.Kind.INTEREST).exists())

    def test_interest_and_fee_cannot_predate_the_opening_of_their_place(self):
        now = timezone.now().replace(second=0, microsecond=0)
        late = make_place(self.saver, 'Late', opened_at=now - timedelta(days=5))
        late_goal = create_goal(
            self.saver, 'Late goal', 0, created_at=now - timedelta(days=5),
        )
        goals.apply_movements(
            self.saver, {late_goal.pk: goals.Movement(late.pk, 500)}, {},
            now - timedelta(days=5) + timedelta(minutes=1),
        )

        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_interest(self.saver, late.pk, 10, occurred_at=now - timedelta(days=6))
        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_fee(self.saver, late.pk, 10, occurred_at=now - timedelta(days=6))
        goals.apply_interest(
            self.saver, late.pk, 10, occurred_at=now - timedelta(days=5) + timedelta(minutes=2),
        )

        self.assertEqual(
            Transaction.objects.filter(kind=Transaction.Kind.INTEREST, place=late).count(), 1,
        )

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from ledger import goals
from ledger.goals import (
    DepositTimeInFuture,
    EntryTimeTooEarly,
    MovementRejected,
    goals_with_balances,
)
from ledger.models import Goal, Transaction
from ledger.places import reactivate_place, retire_place
from ledger.tests.support import (
    apply_movements,
    create_goal,
    default_place,
    fixture_now,
    make_entry,
    make_place,
    next_minute,
)

User = get_user_model()


class ApplyMovementsTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='move-saver', password='unused')
        self.other = User.objects.create_user(username='move-other', password='unused')
        self.goal = create_goal(self.saver, 'Holiday', 1000)
        self.empty = create_goal(self.saver, 'Empty', 0)
        # A batch with both kinds must deposit elsewhere than it withdraws.
        self.savings = make_place(self.saver, 'Savings')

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
            {self.goal.pk: "Withdrawal exceeds the goal's balance in Default place."},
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
                deposit_place=self.savings,
            )

        self.assertEqual(Transaction.objects.filter(goal=self.empty).count(), 0)

    def test_withdrawal_is_checked_against_pre_batch_balance(self):
        apply_movements(
            self.saver,
            {self.goal.pk: 500},
            {self.goal.pk: 1000},
            deposit_place=self.savings,
        )
        self.assertEqual(self.total_of(self.goal), 500)

        with self.assertRaises(MovementRejected):
            apply_movements(
                self.saver,
                {self.goal.pk: 500},
                {self.goal.pk: 1000},
                deposit_place=self.savings,
            )

        self.assertEqual(self.total_of(self.goal), 500)

    def test_valid_batch_writes_signed_rows(self):
        apply_movements(
            self.saver,
            {self.empty.pk: 300},
            {self.goal.pk: 250},
            deposit_place=self.savings,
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
                deposit_place=self.savings,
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
                deposit_place=self.savings,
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

        make_entry(
            goal=self.goal, place=default_place(self.saver),
            kind=Transaction.Kind.WITHDRAWAL, amount_minor=-600,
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


class PlacedMovementsTests(TestCase):
    """Per-place caps and place and time rules, through the real service with explicit places."""

    def setUp(self):
        self.saver = User.objects.create_user(username='placed-saver', password='unused')
        self.other = User.objects.create_user(username='placed-other', password='unused')
        self.bank = make_place(self.saver, 'Bank')
        self.cash = make_place(self.saver, 'Cash')
        self.goal = create_goal(self.saver, 'Trip')
        goals.apply_movements(
            self.saver, {self.goal.pk: goals.Movement(self.bank.pk, 100)}, {},
            next_minute(),
        )
        goals.apply_movements(
            self.saver, {self.goal.pk: goals.Movement(self.cash.pk, 50)}, {},
            next_minute(),
        )

    def balance_in(self, place):
        amounts = Transaction.objects.filter(goal=self.goal, place=place).values_list(
            'amount_minor', flat=True,
        )
        return sum(amounts)

    def test_withdrawal_up_to_the_place_balance_is_accepted(self):
        goals.apply_movements(
            self.saver, {}, {self.goal.pk: goals.Movement(self.bank.pk, 100)},
            fixture_now(),
        )

        self.assertEqual(self.balance_in(self.bank), 0)
        self.assertEqual(self.balance_in(self.cash), 50)

    def test_withdrawal_above_the_place_balance_is_refused_though_the_total_covers_it(self):
        with self.assertRaises(MovementRejected) as ctx:
            goals.apply_movements(
                self.saver, {}, {self.goal.pk: goals.Movement(self.bank.pk, 101)},
                fixture_now(),
            )

        self.assertEqual(
            ctx.exception.errors,
            {self.goal.pk: "Withdrawal exceeds the goal's balance in Bank."},
        )
        self.assertEqual(self.balance_in(self.bank), 100)
        self.assertEqual(self.balance_in(self.cash), 50)

    def test_a_deposit_in_the_same_batch_does_not_raise_the_place_cap(self):
        with self.assertRaises(MovementRejected) as ctx:
            goals.apply_movements(
                self.saver,
                {self.goal.pk: goals.Movement(self.bank.pk, 100)},
                {self.goal.pk: goals.Movement(self.cash.pk, 100)},
                fixture_now(),
            )

        self.assertEqual(
            ctx.exception.errors,
            {self.goal.pk: "Withdrawal exceeds the goal's balance in Cash."},
        )
        self.assertEqual(self.balance_in(self.cash), 50)

    def test_a_foreign_place_is_unknown_and_writes_nothing(self):
        theirs = make_place(self.other, 'Theirs')

        with self.assertRaises(MovementRejected) as ctx:
            goals.apply_movements(
                self.saver, {self.goal.pk: goals.Movement(theirs.pk, 10)}, {},
                fixture_now(),
            )

        self.assertEqual(ctx.exception.errors, {self.goal.pk: 'Unknown place.'})
        self.assertEqual(Transaction.objects.filter(goal=self.goal).count(), 2)

    def test_a_retired_place_refuses_movements_and_writes_nothing(self):
        retired = make_place(self.saver, 'Old')
        retire_place(self.saver, retired.pk, fixture_now())

        with self.assertRaises(MovementRejected) as ctx:
            goals.apply_movements(
                self.saver, {self.goal.pk: goals.Movement(retired.pk, 10)}, {},
                fixture_now(),
            )

        self.assertEqual(ctx.exception.errors, {self.goal.pk: 'Old is retired.'})
        self.assertEqual(Transaction.objects.filter(goal=self.goal).count(), 2)

    def test_a_deposit_time_in_the_future_is_refused_and_writes_nothing(self):
        with self.assertRaises(DepositTimeInFuture):
            goals.apply_movements(
                self.saver,
                {self.goal.pk: goals.Movement(self.bank.pk, 10)},
                {},
                occurred_at=timezone.now() + timedelta(hours=1),
            )

        self.assertEqual(Transaction.objects.filter(goal=self.goal).count(), 2)

    def test_a_saver_supplied_time_is_stored_on_deposits_and_withdrawals(self):
        Transaction.objects.update(occurred_at=timezone.now() - timedelta(days=3))
        chosen = timezone.now() - timedelta(days=2)

        goals.apply_movements(
            self.saver,
            {self.goal.pk: goals.Movement(self.bank.pk, 10)},
            {self.goal.pk: goals.Movement(self.cash.pk, 5)},
            occurred_at=chosen,
        )

        deposit = Transaction.objects.get(
            goal=self.goal, kind=Transaction.Kind.DEPOSIT, amount_minor=10,
        )
        withdrawal = Transaction.objects.get(
            goal=self.goal, kind=Transaction.Kind.WITHDRAWAL, amount_minor=-5,
        )
        self.assertEqual(deposit.occurred_at, chosen)
        self.assertEqual(withdrawal.occurred_at, chosen)

    def test_an_entry_cannot_be_dated_before_the_latest_entry_of_its_place(self):
        now = timezone.now()
        place = self.bank
        Transaction.objects.update(occurred_at=now - timedelta(days=3))
        goals.apply_interest(self.saver, place.pk, 50, occurred_at=now - timedelta(days=2))
        goals.apply_fee(
            self.saver, place.pk, 20, occurred_at=now - timedelta(days=2) + timedelta(minutes=1),
        )

        deposits_before = Transaction.objects.filter(kind=Transaction.Kind.DEPOSIT).count()
        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_movements(
                self.saver,
                {self.goal.pk: goals.Movement(place.pk, 10)},
                {},
                occurred_at=now - timedelta(days=3),
            )
        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_interest(self.saver, place.pk, 10, occurred_at=now - timedelta(days=3))
        self.assertEqual(
            Transaction.objects.filter(kind=Transaction.Kind.DEPOSIT).count(), deposits_before,
        )
        self.assertEqual(Transaction.objects.filter(kind=Transaction.Kind.INTEREST).count(), 1)

        goals.apply_movements(
            self.saver,
            {self.goal.pk: goals.Movement(self.cash.pk, 10)},
            {},
            occurred_at=now - timedelta(days=3) + timedelta(minutes=1),
        )
        goals.apply_movements(
            self.saver,
            {self.goal.pk: goals.Movement(place.pk, 10)},
            {},
            occurred_at=now - timedelta(days=2) + timedelta(minutes=2),
        )

        self.assertEqual(
            Transaction.objects.get(goal=self.goal, place=place, amount_minor=10).occurred_at,
            now - timedelta(days=2) + timedelta(minutes=2),
        )

    def test_an_entry_must_be_later_than_its_goal_creation_by_a_minute(self):
        now = fixture_now()
        created = now - timedelta(days=5)
        goal = create_goal(self.saver, 'New', created_at=created)

        for movement in ('deposit', 'withdrawal'):
            for too_early in (created - timedelta(minutes=1), created):
                with self.subTest(movement=movement, at=too_early):
                    batch = {goal.pk: goals.Movement(self.bank.pk, 10)}
                    args = (batch, {}) if movement == 'deposit' else ({}, batch)
                    with self.assertRaises(EntryTimeTooEarly) as ctx:
                        goals.apply_movements(self.saver, *args, occurred_at=too_early)
                    self.assertEqual(ctx.exception.bound, created)
                    self.assertEqual(ctx.exception.reason, 'New was created then')
        self.assertFalse(Transaction.objects.filter(goal=goal).exists())

        goals.apply_movements(
            self.saver, {goal.pk: goals.Movement(self.bank.pk, 10)}, {},
            occurred_at=created + timedelta(minutes=1),
        )
        goals.apply_movements(
            self.saver, {}, {goal.pk: goals.Movement(self.bank.pk, 10)},
            occurred_at=created + timedelta(minutes=2),
        )
        self.assertEqual(Transaction.objects.filter(goal=goal).count(), 2)

    def test_a_goals_creation_time_does_not_bound_other_goals_or_places(self):
        now = fixture_now()
        goal = create_goal(self.saver, 'New', created_at=now - timedelta(days=5))
        older = create_goal(self.saver, 'Older')
        early = now - timedelta(days=6)

        # The older goal accepts the time that the new goal refuses, in either place.
        for place in (self.bank, self.cash):
            goals.apply_movements(
                self.saver, {older.pk: goals.Movement(place.pk, 10)}, {}, occurred_at=early,
            )
        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_movements(
                self.saver, {goal.pk: goals.Movement(self.cash.pk, 10)}, {}, occurred_at=early,
            )

    def test_a_legacy_goal_created_with_seconds_needs_the_minute_after_its_creation_minute(self):
        now = fixture_now()
        legacy = create_goal(self.saver, 'Legacy', created_at=now - timedelta(days=1))
        Goal.objects.filter(pk=legacy.pk).update(
            created_at=now - timedelta(days=1) + timedelta(seconds=30, microseconds=500),
        )

        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_movements(
                self.saver, {legacy.pk: goals.Movement(self.bank.pk, 10)}, {},
                occurred_at=now - timedelta(days=1),
            )
        goals.apply_movements(
            self.saver, {legacy.pk: goals.Movement(self.bank.pk, 10)}, {},
            occurred_at=now - timedelta(days=1) + timedelta(minutes=1),
        )

        self.assertEqual(Transaction.objects.filter(goal=legacy).count(), 1)

    def test_deposit_time_is_bound_by_its_own_goal_and_place_only(self):
        now = timezone.now()
        other_goal = create_goal(self.saver, 'Car')
        Transaction.objects.update(occurred_at=now - timedelta(days=10))
        goals.apply_movements(
            self.saver,
            {self.goal.pk: goals.Movement(self.bank.pk, 10)},
            {},
            occurred_at=now - timedelta(days=2),
        )

        for goal, place in ((other_goal, self.bank), (self.goal, self.cash)):
            goals.apply_movements(
                self.saver,
                {goal.pk: goals.Movement(place.pk, 10)},
                {},
                occurred_at=now - timedelta(days=3),
            )
        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_movements(
                self.saver,
                {self.goal.pk: goals.Movement(self.bank.pk, 10)},
                {},
                occurred_at=now - timedelta(days=3),
            )
        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_movements(
                self.saver,
                {},
                {self.goal.pk: goals.Movement(self.bank.pk, 10)},
                occurred_at=now - timedelta(days=3),
            )

    def test_an_interest_or_fee_closes_its_whole_place_to_back_dated_goal_entries(self):
        now = timezone.now()
        other_goal = create_goal(self.saver, 'Car')
        Transaction.objects.update(occurred_at=now - timedelta(days=10))
        goals.apply_interest(self.saver, self.bank.pk, 5, occurred_at=now - timedelta(days=2))
        goals.apply_fee(self.saver, self.cash.pk, 5, occurred_at=now - timedelta(days=1))

        # The interest at the bank blocks every goal there, including one with no bank history.
        for goal in (self.goal, other_goal):
            with self.assertRaises(EntryTimeTooEarly):
                goals.apply_movements(
                    self.saver,
                    {goal.pk: goals.Movement(self.bank.pk, 10)},
                    {},
                    occurred_at=now - timedelta(days=3),
                )
        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_fee(self.saver, self.bank.pk, 5, occurred_at=now - timedelta(days=3))
        # The interest's own minute is refused too; the minute after it is fine at the bank, and
        # the cash place is untouched by the bank's interest.
        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_movements(
                self.saver,
                {self.goal.pk: goals.Movement(self.bank.pk, 10)},
                {},
                occurred_at=now - timedelta(days=2),
            )
        goals.apply_movements(
            self.saver,
            {self.goal.pk: goals.Movement(self.bank.pk, 10)},
            {},
            occurred_at=now - timedelta(days=2) + timedelta(minutes=1),
        )
        goals.apply_movements(
            self.saver,
            {other_goal.pk: goals.Movement(self.cash.pk, 10)},
            {},
            occurred_at=now - timedelta(days=1) + timedelta(minutes=1),
        )
        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_movements(
                self.saver,
                {other_goal.pk: goals.Movement(self.cash.pk, 10)},
                {},
                occurred_at=now - timedelta(days=2),
            )

    def test_entries_in_one_scope_never_share_a_minute_and_stay_in_entry_order(self):
        now = fixture_now()
        other_goal = create_goal(self.saver, 'Car')
        goals.apply_movements(
            self.saver, {self.goal.pk: goals.Movement(self.bank.pk, 10)}, {}, now,
        )

        # Same goal and place, or an interest or fee in the place: the minute is taken.
        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_movements(
                self.saver, {}, {self.goal.pk: goals.Movement(self.bank.pk, 10)}, now,
            )
        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_interest(self.saver, self.bank.pk, 5, now)
        # An unrelated goal in another place is a separate scope; its tie falls back to id order.
        goals.apply_movements(
            self.saver, {other_goal.pk: goals.Movement(self.cash.pk, 10)}, {}, now,
        )

        in_entry_order = list(
            Transaction.objects.filter(occurred_at=now).order_by('occurred_at', 'id')
            .values_list('goal_id', flat=True),
        )
        self.assertEqual(in_entry_order, [self.goal.pk, other_goal.pk])

    def test_a_goal_entry_closes_the_place_to_a_back_dated_interest(self):
        now = timezone.now()
        other_goal = create_goal(self.saver, 'Car')
        Transaction.objects.update(occurred_at=now - timedelta(days=10))
        goals.apply_movements(
            self.saver,
            {other_goal.pk: goals.Movement(self.bank.pk, 10)},
            {},
            occurred_at=now - timedelta(days=2),
        )

        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_interest(self.saver, self.bank.pk, 5, occurred_at=now - timedelta(days=3))
        goals.apply_interest(self.saver, self.cash.pk, 5, occurred_at=now - timedelta(days=3))


class PlaceOpeningBoundTests(TestCase):
    """An entry into a place cannot predate that place's latest opened or reactivated time."""

    def setUp(self):
        self.saver = User.objects.create_user(username='opening-saver', password='unused')
        self.now = timezone.now().replace(second=0, microsecond=0)
        self.trip = create_goal(self.saver, 'Trip')

    def test_deposit_before_the_opening_is_refused_and_the_next_minute_is_accepted(self):
        bank = make_place(self.saver, 'Bank', opened_at=self.now - timedelta(days=5))

        for too_early in (self.now - timedelta(days=6), self.now - timedelta(days=5)):
            with self.subTest(at=too_early):
                with self.assertRaises(EntryTimeTooEarly) as ctx:
                    goals.apply_movements(
                        self.saver,
                        {self.trip.pk: goals.Movement(bank.pk, 10)},
                        {},
                        occurred_at=too_early,
                    )
                self.assertEqual(ctx.exception.bound, self.now - timedelta(days=5))
                self.assertEqual(ctx.exception.reason, 'Bank was opened then')
        self.assertFalse(Transaction.objects.exists())

        goals.apply_movements(
            self.saver,
            {self.trip.pk: goals.Movement(bank.pk, 10)},
            {},
            occurred_at=self.now - timedelta(days=5) + timedelta(minutes=1),
        )
        self.assertEqual(Transaction.objects.count(), 1)

    def test_deposit_inside_a_retired_then_reactivated_window_is_refused(self):
        bank = make_place(self.saver, 'Bank', opened_at=self.now - timedelta(days=10))
        retire_place(self.saver, bank.pk, occurred_at=self.now - timedelta(days=8))
        reactivate_place(self.saver, bank.pk, occurred_at=self.now - timedelta(days=4))

        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_movements(
                self.saver,
                {self.trip.pk: goals.Movement(bank.pk, 10)},
                {},
                occurred_at=self.now - timedelta(days=6),
            )
        goals.apply_movements(
            self.saver,
            {self.trip.pk: goals.Movement(bank.pk, 10)},
            {},
            occurred_at=self.now - timedelta(days=4) + timedelta(minutes=1),
        )
        self.assertEqual(Transaction.objects.filter(kind=Transaction.Kind.DEPOSIT).count(), 1)

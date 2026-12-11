import random
from datetime import UTC, datetime, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase

from ledger import goals
from ledger.goals import FeeRejected, goals_with_balances
from ledger.models import Goal, Transaction
from ledger.places import retire_place
from ledger.tests.support import apply_fee, apply_interest, create_goal, fixture_now, make_place

User = get_user_model()
_JAN_1 = datetime(2001, 1, 1, tzinfo=UTC)
_JAN_2 = datetime(2001, 1, 2, tzinfo=UTC)


class FeeServiceTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='fee-saver', password='unused')

    def balances(self):
        return [goal.balance_minor for goal in goals_with_balances(self.saver)]

    def fee_rows(self):
        return Transaction.objects.filter(kind=Transaction.Kind.FEE)

    def test_the_fee_remainder_spills_to_the_next_oldest_goal_when_the_oldest_has_no_room(self):
        create_goal(self.saver, 'Oldest', 5)
        create_goal(self.saver, 'Middle', 5)
        create_goal(self.saver, 'Newest', 5)

        apply_fee(self.saver, 14)

        # Floors are 4, 4, 4 (sum 12). The 2 leftover units go oldest first: the oldest
        # takes 1 (its room), the middle takes the spilled 1, and the newest takes nothing more.
        self.assertEqual(self.balances(), [0, 0, 1])
        self.assertEqual(sorted(self.fee_rows().values_list('amount_minor', flat=True)),
                         [-5, -5, -4])

    def test_the_fee_remainder_goes_to_the_oldest_goal_even_when_it_has_the_higher_pk(self):
        first_created = create_goal(self.saver, 'Created first', 5)
        second_created = create_goal(self.saver, 'Created second', 5)
        # Make the lower-pk goal the newer one, so pk order and age order disagree.
        newer_than_second = second_created.created_at + timedelta(days=1)
        Goal.objects.filter(pk=first_created.pk).update(created_at=newer_than_second)

        apply_fee(self.saver, 1)

        balances_by_name = {
            goal.name: goal.balance_minor for goal in goals_with_balances(self.saver)
        }
        self.assertEqual(balances_by_name, {'Created first': 5, 'Created second': 4})

    def test_the_fee_remainder_follows_the_entered_creation_time_not_the_recording_order(self):
        create_goal(self.saver, 'Created 02.01', 5, created_at=_JAN_2)
        earlier = create_goal(self.saver, 'Created 01.01', 5, created_at=_JAN_1)

        apply_fee(self.saver, 1)

        self.assertEqual(Transaction.objects.get(kind=Transaction.Kind.FEE).goal_id, earlier.pk)

    def test_goals_created_at_the_same_time_take_the_fee_remainder_in_id_order(self):
        first = create_goal(self.saver, 'First', 5, created_at=_JAN_1)
        create_goal(self.saver, 'Second', 5, created_at=_JAN_1)

        apply_fee(self.saver, 1)

        self.assertEqual(Transaction.objects.get(kind=Transaction.Kind.FEE).goal_id, first.pk)

    def test_the_rows_of_one_fee_share_an_entry_id_and_are_negative(self):
        create_goal(self.saver, 'First', 1000)
        create_goal(self.saver, 'Second', 2000)

        entry_id = apply_fee(self.saver, 300)

        rows = self.fee_rows()
        self.assertEqual(rows.count(), 2)
        self.assertEqual({row.entry_id for row in rows}, {entry_id})
        self.assertTrue(all(row.amount_minor < 0 for row in rows))
        self.assertEqual(sum(row.amount_minor for row in rows), -300)

    def test_a_fee_with_no_balance_anywhere_is_rejected_and_writes_nothing(self):
        create_goal(self.saver, 'Empty', 0)

        with self.assertRaises(FeeRejected) as rejected:
            apply_fee(self.saver, 100)

        self.assertEqual(str(rejected.exception),
                         'There is no balance in this place to take a fee from.')
        self.assertFalse(self.fee_rows().exists())

    def test_a_fee_equal_to_the_total_drains_every_goal_to_zero(self):
        create_goal(self.saver, 'First', 700)
        create_goal(self.saver, 'Second', 300)

        apply_fee(self.saver, 1000)

        self.assertEqual(self.balances(), [0, 0])

    def test_no_goal_goes_negative_across_a_random_sequence_of_interest_and_fees(self):
        rng = random.Random(20261021)
        for index in range(3):
            create_goal(self.saver, f'Goal {index}', rng.randint(0, 5000))
        expected_total = sum(self.balances())

        for _ in range(60):
            total = sum(self.balances())
            if rng.random() < 0.5:
                amount = rng.randint(1, 500)
                apply_interest(self.saver, amount)
                expected_total += amount
            else:
                amount = rng.randint(1, max(1, total + 200))
                try:
                    apply_fee(self.saver, amount)
                except FeeRejected:
                    self.assertGreater(amount, total)
                else:
                    expected_total -= amount

            balances = self.balances()
            self.assertTrue(all(balance >= 0 for balance in balances), balances)
            self.assertEqual(sum(balances), expected_total)

    def test_a_fee_over_the_total_is_rejected_and_changes_no_balance(self):
        create_goal(self.saver, 'First', 500)
        create_goal(self.saver, 'Second', 300)

        with self.assertRaises(FeeRejected) as rejected:
            apply_fee(self.saver, 801)

        self.assertEqual(str(rejected.exception),
                         'The fee is more than the money in this place.')
        self.assertEqual(self.balances(), [500, 300])
        self.assertFalse(self.fee_rows().exists())


class PlacedFeeTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='placed-fee', password='unused')
        self.bank = make_place(self.saver, 'Bank')
        self.cash = make_place(self.saver, 'Cash')

    def fee_rows(self):
        return Transaction.objects.filter(kind=Transaction.Kind.FEE)

    def test_a_fee_above_the_place_total_is_refused_even_when_the_account_total_covers_it(self):
        create_goal(self.saver, 'In bank', 100, place=self.bank)
        create_goal(self.saver, 'In cash', 1000, place=self.cash)

        with self.assertRaises(FeeRejected) as rejected:
            goals.apply_fee(self.saver, self.bank.pk, 500, fixture_now())

        self.assertEqual(str(rejected.exception), 'The fee is more than the money in this place.')
        self.assertFalse(self.fee_rows().exists())

    def test_a_retired_place_refuses_a_fee(self):
        create_goal(self.saver, 'In cash', 1000, place=self.cash)
        retire_place(self.saver, self.bank.pk, fixture_now())

        with self.assertRaises(FeeRejected) as rejected:
            goals.apply_fee(self.saver, self.bank.pk, 10, fixture_now())

        self.assertEqual(str(rejected.exception), 'Bank is retired.')
        self.assertFalse(self.fee_rows().exists())

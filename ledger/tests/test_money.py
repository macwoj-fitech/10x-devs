import math
import random
from decimal import Decimal
from fractions import Fraction

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from ledger.money import from_decimal, split_fee_oldest_first, split_proportionally, to_decimal


class RoundTripTests(SimpleTestCase):
    def test_round_trips_through_minor_units(self):
        for minor_units in (0, 1, 123, 99_999_999_999, -250):
            with self.subTest(minor_units=minor_units):
                self.assertEqual(from_decimal(to_decimal(minor_units)), minor_units)

    def test_from_decimal_scales_by_one_hundred(self):
        self.assertEqual(from_decimal(Decimal('12.34')), 1234)
        self.assertEqual(from_decimal(Decimal('-2.50')), -250)


class FromDecimalRefusalTests(SimpleTestCase):
    def test_accepts_trailing_zero_past_two_places(self):
        self.assertEqual(from_decimal(Decimal('1.230')), 123)

    def test_refuses_a_third_significant_decimal_place(self):
        with self.assertRaises(ValidationError):
            from_decimal(Decimal('1.234'))

    def test_refuses_a_float(self):
        with self.assertRaises(ValidationError):
            from_decimal(1.23)  # type: ignore[arg-type]

    def test_refuses_non_finite_values(self):
        for value in ('NaN', 'Infinity', '-Infinity'):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                from_decimal(Decimal(value))


class ToDecimalTests(SimpleTestCase):
    def test_always_has_exactly_two_decimal_places(self):
        self.assertEqual(str(to_decimal(5)), '0.05')
        self.assertEqual(str(to_decimal(0)), '0.00')
        self.assertEqual(str(to_decimal(500)), '5.00')
        self.assertEqual(str(to_decimal(-250)), '-2.50')


class SplitProportionallyTests(SimpleTestCase):
    def test_shares_sum_exactly_to_the_amount(self):
        cases = (
            (100, [1, 2, 3]),
            (1, [7, 7, 7]),
            (99_999, [123, 4567, 89]),
            (250, [1]),
            (10_000, [3, 0, 5, 11, 1]),
        )
        for amount, balances in cases:
            with self.subTest(amount=amount, balances=balances):
                shares = split_proportionally(amount, balances)
                self.assertEqual(sum(shares), amount)
                self.assertTrue(all(share >= 0 for share in shares))

    def test_single_goal_receives_the_whole_amount(self):
        self.assertEqual(split_proportionally(1000, [500]), [1000])

    def test_uneven_division_leftover_goes_to_the_largest_balance(self):
        # Floors are 16, 33, 50 (sum 99); the leftover 1 goes to the largest balance.
        self.assertEqual(split_proportionally(100, [1, 2, 3]), [16, 33, 51])

    def test_tie_for_largest_gives_the_leftover_to_the_earlier_index(self):
        # Floors are 2, 1, 2 (sum 5); the leftover 2 goes to index 0, not index 2.
        self.assertEqual(split_proportionally(7, [5, 3, 5]), [4, 1, 2])

    def test_tie_for_largest_not_at_index_zero_gives_leftover_to_earliest_tied(self):
        # Floors are 1, 4, 4 (sum 9); the leftover 1 goes to index 1, the earlier of the tied 5s.
        self.assertEqual(split_proportionally(10, [2, 5, 5]), [1, 5, 4])

    def test_equal_balances_give_the_leftover_to_the_first(self):
        self.assertEqual(split_proportionally(3, [1, 1]), [2, 1])

    def test_zero_balance_goal_receives_a_zero_share(self):
        self.assertEqual(split_proportionally(100, [0, 300, 700]), [0, 30, 70])

    def test_zero_balance_goal_between_funded_goals_gets_no_leftover(self):
        # Floors are 33, 0, 66 (sum 99); the leftover 1 goes to index 2, the largest balance.
        self.assertEqual(split_proportionally(100, [1, 0, 2]), [33, 0, 67])

    def test_stays_exact_beyond_float_precision(self):
        amount = 2**53 + 1
        self.assertEqual(split_proportionally(amount, [1, 1]), [2**52 + 1, 2**52])

    def test_seeded_random_inputs_keep_floor_shares_and_leftover_to_earliest_largest(self):
        rng = random.Random(20261015)
        for case in range(500):
            amount = rng.randint(1, 10**9)
            balances = [rng.randint(0, 10**6) for _ in range(rng.randint(1, 6))]
            if sum(balances) == 0:
                balances[0] = 1
            with self.subTest(case=case, amount=amount, balances=balances):
                total = sum(balances)
                # Fraction, not //, so the expected values do not copy the formula under test.
                floors = [math.floor(Fraction(amount * balance, total)) for balance in balances]
                leftover = amount - sum(floors)
                leftover_index = balances.index(max(balances))

                shares = split_proportionally(amount, balances)

                self.assertEqual(sum(shares), amount)
                self.assertTrue(0 <= leftover < len(balances))
                self.assertEqual(shares[leftover_index], floors[leftover_index] + leftover)
                for index, share in enumerate(shares):
                    if index != leftover_index:
                        self.assertEqual(share, floors[index])


class SplitFeeOldestFirstTests(SimpleTestCase):
    def test_fee_spills_to_the_next_oldest_goal_once_an_older_goal_is_full(self):
        # Floors are 0, 0, 0; the leftover 2 fills the two oldest goals, one unit each.
        self.assertEqual(split_fee_oldest_first(2, [1, 1, 1]), [1, 1, 0])
        # Floors are 4, 4, 4; the leftover 2 fills the first two goals' room of 1 each.
        self.assertEqual(split_fee_oldest_first(14, [5, 5, 5]), [5, 5, 4])

    def test_fee_equal_to_the_total_takes_every_goal_to_zero(self):
        self.assertEqual(split_fee_oldest_first(10, [3, 0, 7]), [3, 0, 7])

    def test_zero_balance_goal_in_the_middle_never_receives(self):
        # Floors are 1, 0, 1; the leftover 1 goes to the oldest goal with room.
        self.assertEqual(split_fee_oldest_first(3, [5, 0, 5]), [2, 0, 1])

    def test_seeded_random_inputs_match_a_plain_loop_oracle(self):
        rng = random.Random(20261020)
        for case in range(500):
            max_balance = rng.choice((20, 10**6))
            balances = [rng.randint(0, max_balance) for _ in range(rng.randint(1, 6))]
            if sum(balances) == 0:
                balances[0] = 1
            total = sum(balances)
            amount = rng.randint(1, total)

            with self.subTest(case=case, amount=amount, balances=balances):
                # Oracle: exact floors via Fraction, then a plain oldest-first loop.
                expected = [math.floor(Fraction(amount * balance, total)) for balance in balances]
                leftover = amount - sum(expected)
                for index, balance in enumerate(balances):
                    taken = min(leftover, balance - expected[index])
                    expected[index] += taken
                    leftover -= taken

                shares = split_fee_oldest_first(amount, balances)

                self.assertEqual(shares, expected)
                self.assertEqual(sum(shares), amount)
                for share, balance in zip(shares, balances, strict=True):
                    self.assertTrue(0 <= share <= balance)


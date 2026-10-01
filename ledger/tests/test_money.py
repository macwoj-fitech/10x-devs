from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from ledger.money import from_decimal, to_decimal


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

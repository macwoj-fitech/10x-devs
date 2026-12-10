from datetime import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from ledger import goals
from ledger.admin_identity import sync_admin_account
from ledger.forms import ENTRY_TIME_ZONE
from ledger.places import retire_place
from ledger.tests.support import fixture_now, make_place
from ledger.tests.test_admin_http import SAVER_INITIAL_PASSWORD as SAVER_PASSWORD
from ledger.tests.test_admin_http import SAVER_USERNAME
from ledger.tests.test_admin_identity import TEST_PASSWORD, TEST_USERNAME

User = get_user_model()


def polish(day: int, hour: int = 0, minute: int = 0) -> datetime:
    """A time on 2025-01-<day>, typed as Polish local time."""
    return datetime(2025, 1, day, hour, minute, tzinfo=ENTRY_TIME_ZONE)


def row(name: str, smallest: str, largest: str, retired: bool = False) -> dict:
    return {
        'name': name,
        'retired': retired,
        'smallest': Decimal(smallest),
        'largest': Decimal(largest),
    }


@override_settings(
    ADMIN_USERNAME=TEST_USERNAME,
    ADMIN_PASSWORD=TEST_PASSWORD,
    SECURE_SSL_REDIRECT=False,
)
class DepositLookupTests(TestCase):
    def setUp(self):
        User.objects.all().delete()
        sync_admin_account('default')
        self.saver = User.objects.create_user(username=SAVER_USERNAME, password=SAVER_PASSWORD)
        self.client.force_login(self.saver)
        self.bank = make_place(self.saver, 'Bank')
        self.cash = make_place(self.saver, 'Cash')
        self.holiday = goals.create_goal(self.saver, 'Holiday', 0)
        self.car = goals.create_goal(self.saver, 'Car', 0)

    def _deposit(self, goal, place, amount_minor, when):
        goals.apply_movements(
            self.saver, {goal.pk: goals.Movement(place.pk, amount_minor)}, {}, occurred_at=when,
        )

    def _withdraw(self, goal, place, amount_minor, when):
        goals.apply_movements(
            self.saver, {}, {goal.pk: goals.Movement(place.pk, amount_minor)}, occurred_at=when,
        )

    def _lookup(self, day=2, month=1, year=2025):
        return self.client.get(
            reverse('deposit_lookup'), {'date_0': day, 'date_1': month, 'date_2': year},
        )

    def test_shows_smallest_and_largest_single_deposit_per_place(self):
        self._deposit(self.holiday, self.bank, 1000, polish(2, 9))
        self._deposit(self.car, self.bank, 5000, polish(2, 10))
        self._deposit(self.car, self.cash, 700, polish(2, 11))

        response = self._lookup()

        self.assertEqual(response.context['rows'], [
            row('Bank', '10.00', '50.00'),
            row('Cash', '7.00', '7.00'),
        ])

    def test_other_days_other_savers_interest_fees_and_withdrawals_are_excluded(self):
        self._deposit(self.holiday, self.bank, 1000, polish(1, 12))
        self._deposit(self.holiday, self.bank, 3000, polish(2, 12))
        self._deposit(self.car, self.cash, 2000, polish(3, 12))
        self._withdraw(self.holiday, self.bank, 500, polish(2, 13))
        goals.apply_interest(self.saver, self.bank.pk, 900, occurred_at=polish(2, 14))
        other = User.objects.create_user(username='lookup-other', password='unused')
        other_goal = goals.create_goal(other, 'Theirs', 0)
        elsewhere = make_place(other, 'Elsewhere')
        goals.apply_movements(
            other,
            {other_goal.pk: goals.Movement(elsewhere.pk, 99999)},
            {},
            occurred_at=polish(2, 15),
        )

        response = self._lookup()

        self.assertEqual(response.context['rows'], [row('Bank', '30.00', '30.00')])

    def test_starting_amount_closed_goal_and_retired_place_are_included(self):
        gift = goals.create_goal(
            self.saver, 'Gift', 4200, place_id=self.cash.pk, occurred_at=polish(2, 8),
        )
        self._deposit(self.holiday, self.bank, 2000, polish(2, 9))
        self._withdraw(self.holiday, self.bank, 2000, polish(2, 10))
        goals.close_goal(self.saver, self.holiday.pk, fixture_now())
        self._deposit(self.car, self.cash, 1000, polish(2, 11))
        self._withdraw(self.car, self.cash, 1000, polish(2, 12))
        self._withdraw(gift, self.cash, 4200, polish(2, 13))
        retire_place(self.saver, self.cash.pk)

        response = self._lookup()

        self.assertEqual(response.context['rows'], [
            row('Bank', '20.00', '20.00'),
            row('Cash', '10.00', '42.00', retired=True),
        ])

    def test_midnight_boundaries_use_polish_days(self):
        self._deposit(self.holiday, self.bank, 1100, polish(1, 23, 59))
        self._deposit(self.holiday, self.bank, 2200, polish(2, 0, 0))
        self._deposit(self.holiday, self.bank, 3300, polish(2, 23, 59))

        self.assertEqual(self._lookup(day=1).context['rows'], [row('Bank', '11.00', '11.00')])
        self.assertEqual(self._lookup(day=2).context['rows'], [row('Bank', '22.00', '33.00')])

    def test_back_dated_deposit_lands_on_its_entered_day(self):
        self._deposit(self.holiday, self.bank, 1500, polish(2, 10))
        self._deposit(self.car, self.bank, 2500, polish(1, 10))

        self.assertEqual(self._lookup(day=1).context['rows'], [row('Bank', '25.00', '25.00')])
        self.assertEqual(self._lookup(day=2).context['rows'], [row('Bank', '15.00', '15.00')])

    def test_empty_day_says_so_and_invalid_date_shows_a_form_error(self):
        empty = self._lookup(day=5)
        invalid = self._lookup(day=31, month=2)

        self.assertContains(empty, 'No deposits on this date.')
        self.assertContains(invalid, 'Enter a real date.')
        self.assertNotContains(invalid, 'No deposits on this date.')

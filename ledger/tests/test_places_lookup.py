import re
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from ledger import goals
from ledger.forms import ENTRY_TIME_ZONE
from ledger.goals import EntryTimeTaken
from ledger.places import (
    places_on_date,
    polish_day_bounds,
    polish_today,
    reactivate_place,
    retire_place,
)
from ledger.tests.support import create_goal, fixture_now, make_place

User = get_user_model()


def polish(day: int, hour: int = 0, minute: int = 0) -> datetime:
    """A time on 2025-01-<day>, typed as Polish local time."""
    return datetime(2025, 1, day, hour, minute, tzinfo=ENTRY_TIME_ZONE)


def date_params(day: int, month: int = 1, year: int = 2025) -> dict[str, int]:
    return {'date_0': day, 'date_1': month, 'date_2': year}


class PlacesLookupTestCase(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='lookup-saver', password='unused')
        self.client.force_login(self.saver)

    def _deposit(self, goal, place, amount_minor, when):
        goals.apply_movements(
            self.saver, {goal.pk: goals.Movement(place.pk, amount_minor)}, {}, occurred_at=when,
        )

    def _withdraw(self, goal, place, amount_minor, when):
        goals.apply_movements(
            self.saver, {}, {goal.pk: goals.Movement(place.pk, amount_minor)}, occurred_at=when,
        )


class PlacesOnDateTests(PlacesLookupTestCase):
    def setUp(self):
        super().setUp()
        self.bank = make_place(self.saver, 'Bank')
        self.cash = make_place(self.saver, 'Cash')
        self.holiday = create_goal(self.saver, 'Holiday')
        self.car = create_goal(self.saver, 'Car')

    def _on(self, day: int, saver=None) -> dict[str, dict]:
        start, end = polish_day_bounds(date(2025, 1, day))
        return {row['name']: row for row in places_on_date(saver or self.saver, start, end)}

    def test_the_largest_balance_replays_the_day_from_the_balance_carried_in(self):
        self._deposit(self.holiday, self.bank, 4000, polish(1, 9))
        self._deposit(self.holiday, self.cash, 4000, polish(1, 9))
        self._deposit(self.car, self.bank, 1000, polish(2, 9))
        self._withdraw(self.holiday, self.bank, 2000, polish(2, 10))
        self._withdraw(self.holiday, self.cash, 2000, polish(2, 9))
        self._deposit(self.car, self.cash, 1000, polish(2, 10))

        rows = self._on(2)

        self.assertEqual(rows['Bank']['largest_minor'], 5000)
        self.assertEqual(rows['Cash']['largest_minor'], 4000)

    def test_a_deposit_and_a_withdrawal_cannot_share_a_minute_in_one_place(self):
        # The replay order of such a pair would depend on recording order, so it is refused.
        self._deposit(self.holiday, self.bank, 4000, polish(1, 9))

        with self.assertRaises(EntryTimeTaken):
            goals.apply_movements(
                self.saver,
                {self.car.pk: goals.Movement(self.bank.pk, 1000)},
                {self.holiday.pk: goals.Movement(self.bank.pk, 2000)},
                occurred_at=polish(2, 10),
            )

        # Nothing was recorded on day 2, so the place held what day 1 left in it.
        self.assertEqual(self._on(2)['Bank']['largest_minor'], 4000)

    def test_interest_and_fees_count_toward_the_balance(self):
        self._deposit(self.holiday, self.bank, 4000, polish(1, 9))
        goals.apply_interest(self.saver, self.bank.pk, 500, occurred_at=polish(2, 10))
        goals.apply_fee(self.saver, self.bank.pk, 3000, occurred_at=polish(2, 11))

        self.assertEqual(self._on(2)['Bank']['largest_minor'], 4500)

    def test_a_closed_goal_counts(self):
        self._deposit(self.holiday, self.bank, 2000, polish(1, 9))
        self._withdraw(self.holiday, self.bank, 2000, polish(1, 10))
        goals.close_goal(self.saver, self.holiday.pk, fixture_now())

        self.assertEqual(self._on(1)['Bank']['largest_minor'], 2000)

    def test_a_day_without_an_entry_has_the_balance_carried_in(self):
        self._deposit(self.holiday, self.bank, 4000, polish(1, 9))

        rows = self._on(2)

        self.assertEqual(rows['Bank']['largest_minor'], 4000)
        self.assertEqual(rows['Cash']['largest_minor'], 0)

    def test_the_largest_balance_follows_polish_midnights(self):
        self._deposit(self.holiday, self.bank, 1100, polish(1, 23, 59))
        self._deposit(self.holiday, self.bank, 2200, polish(2, 0, 0))
        self._deposit(self.holiday, self.bank, 3300, polish(2, 23, 59))

        self.assertEqual(self._on(1)['Bank']['largest_minor'], 1100)
        self.assertEqual(self._on(2)['Bank']['largest_minor'], 6600)
        self.assertEqual(self._on(3)['Bank']['largest_minor'], 6600)

    def test_the_current_balance_is_the_balance_now_whatever_the_day(self):
        self._deposit(self.holiday, self.bank, 4000, polish(1, 9))
        self._withdraw(self.holiday, self.bank, 1500, polish(3, 9))

        self.assertEqual(self._on(1)['Bank']['balance_minor'], 2500)

    def test_a_place_not_yet_opened_that_day_is_absent(self):
        make_place(self.saver, 'Late', opened_at=polish(3, 0, 0))

        self.assertNotIn('Late', self._on(2))
        self.assertIn('Late', self._on(3))

    def test_the_status_is_the_one_in_force_at_the_end_of_the_day(self):
        retire_place(self.saver, self.cash.pk, polish(5, 12))
        reactivate_place(self.saver, self.cash.pk, polish(10, 0, 0))

        retired = [day for day in range(1, 12) if self._on(day)['Cash']['retired']]

        self.assertEqual(retired, [5, 6, 7, 8, 9])

    def test_a_place_retired_at_midnight_is_retired_from_that_day_on(self):
        retire_place(self.saver, self.cash.pk, polish(5, 0, 0))

        self.assertFalse(self._on(4)['Cash']['retired'])
        self.assertTrue(self._on(5)['Cash']['retired'])

    def test_other_savers_places_and_entries_are_ignored(self):
        other = User.objects.create_user(username='lookup-other', password='unused')
        other_goal = create_goal(other, 'Theirs')
        elsewhere = make_place(other, 'Elsewhere')
        goals.apply_movements(
            other,
            {other_goal.pk: goals.Movement(elsewhere.pk, 99999)},
            {},
            occurred_at=polish(2, 15),
        )
        self._deposit(self.holiday, self.bank, 1000, polish(2, 9))

        mine = self._on(2)

        self.assertEqual(list(mine), ['Bank', 'Cash'])
        self.assertEqual(mine['Bank']['largest_minor'], 1000)
        self.assertEqual(list(self._on(2, saver=other)), ['Elsewhere'])


class PlacesLookupPageTests(PlacesLookupTestCase):
    def _lookup(self, **params):
        return self.client.get(reverse('places_lookup'), params)

    def _names(self, response) -> list[str]:
        return [row['name'] for row in response.context['rows']]

    def _status_history(self):
        cash = make_place(self.saver, 'Cash')
        bank = make_place(self.saver, 'Bank')
        retire_place(self.saver, cash.pk, polish(5, 12))
        reactivate_place(self.saver, cash.pk, polish(10, 12))
        return cash, bank

    def test_today_shows_the_current_balance_and_not_the_largest_in_order(self):
        place = make_place(self.saver, 'Bank')
        self._deposit(create_goal(self.saver, 'Holiday'), place, 1250, fixture_now())

        response = self._lookup()

        content = response.content.decode()
        table = content[content.index('<table'):]
        positions = [
            table.index(label) for label in ('Place', 'Current balance', 'Status', 'Retire')
        ]
        self.assertEqual(positions, sorted(positions))
        self.assertNotContains(response, 'Date largest balance')
        self.assertIn('12.50', table)
        self.assertEqual(response.context['rows'][0]['balance'], Decimal('12.50'))

    def test_a_past_date_shows_the_largest_balance_and_not_the_current_one(self):
        place = make_place(self.saver, 'Bank')
        goal = create_goal(self.saver, 'Holiday')
        self._deposit(goal, place, 1250, polish(3, 9))
        self._withdraw(goal, place, 250, polish(4, 9))

        response = self._lookup(**date_params(3))

        content = response.content.decode()
        table = content[content.index('<table'):]
        positions = [table.index(label) for label in ('Place', 'Date largest balance', 'Status')]
        self.assertEqual(positions, sorted(positions))
        self.assertNotContains(response, 'Current balance')
        self.assertIn('12.50', table)
        self.assertEqual(response.context['rows'][0]['largest'], Decimal('12.50'))

    def test_a_past_date_hides_the_actions(self):
        make_place(self.saver, 'Bank')
        retired = make_place(self.saver, 'Old')
        retire_place(self.saver, retired.pk, polish(2, 9))

        response = self._lookup(**date_params(3))

        self.assertContains(response, 'Date largest balance')
        self.assertContains(response, 'Status')
        self.assertNotContains(response, 'Retire')
        self.assertNotContains(response, 'Reactivate')

    def test_a_day_without_an_entry_shows_the_balance_the_place_held(self):
        bank = make_place(self.saver, 'Bank')
        make_place(self.saver, 'Cash')
        self._deposit(create_goal(self.saver, 'Holiday'), bank, 4000, polish(1, 9))

        response = self._lookup(**date_params(3))

        rows = {row['name']: row['largest'] for row in response.context['rows']}
        self.assertEqual(rows, {'Bank': Decimal('40.00'), 'Cash': Decimal('0.00')})
        self.assertNotContains(response, '—')

    def test_a_future_date_is_refused_with_no_table(self):
        make_place(self.saver, 'Bank')
        tomorrow = polish_today() + timedelta(days=1)

        response = self._lookup(
            date_0=tomorrow.day, date_1=tomorrow.month, date_2=tomorrow.year,
        )

        self.assertContains(
            response, f'The date cannot be in the future. Today is {polish_today():%d-%m-%Y}.',
        )
        self.assertNotContains(response, 'Date largest balance')

    def test_an_incomplete_or_unreal_date_is_refused_with_no_table(self):
        make_place(self.saver, 'Bank')

        unreal = self._lookup(**date_params(31, 2))
        incomplete = self._lookup(date_0=5)

        self.assertContains(unreal, 'Enter a real date.')
        self.assertContains(incomplete, 'This field is required.')
        for response in (unreal, incomplete):
            self.assertNotContains(response, 'Date largest balance')

    def test_an_unknown_status_is_refused_with_no_table(self):
        make_place(self.saver, 'Bank')

        response = self._lookup(status='closed')

        self.assertContains(response, 'Choose All, Active or Inactive.')
        self.assertNotContains(response, 'Date largest balance')

    def test_set_to_today_drops_the_date_and_keeps_the_status(self):
        self._status_history()

        past = self._lookup(**date_params(7), status='inactive')
        today = self.client.get(past.context['today_url'])

        self.assertEqual(past.context['today_url'], f'{reverse("places_lookup")}?status=inactive')
        self.assertContains(past, f'href="{past.context["today_url"]}"')
        self.assertTrue(today.context['is_today'])
        self.assertEqual(today.context['status'], 'inactive')

    def test_the_status_switch_filters_by_the_status_on_the_chosen_date(self):
        self._status_history()

        def names(status, **date):
            return self._names(self._lookup(**date, status=status))

        self.assertEqual(names('inactive', **date_params(7)), ['Cash'])
        self.assertEqual(names('active', **date_params(7)), ['Bank'])
        self.assertEqual(names('all', **date_params(7)), ['Cash', 'Bank'])
        self.assertEqual(names('inactive'), [])
        self.assertEqual(names('active'), ['Cash', 'Bank'])
        self.assertEqual(names('all'), ['Cash', 'Bank'])

    def test_a_missing_status_means_all(self):
        self._status_history()

        response = self._lookup(**date_params(7))

        self.assertEqual(self._names(response), ['Cash', 'Bank'])

    def test_the_status_is_a_drop_down_to_the_right_of_the_date_with_three_options(self):
        response = self._lookup(**date_params(7), status='active')

        content = response.content.decode()
        form = content[content.index('<form'):content.index('</form>')]
        self.assertLess(form.index('Date (Polish time)'), form.index('Status'))
        self.assertLess(form.index('name="date_2"'), form.index('name="status"'))
        options = form[form.index('name="status"'):]
        self.assertEqual(
            [options.index(label) for label in ('All', 'Active', 'Inactive')],
            sorted(options.index(label) for label in ('All', 'Active', 'Inactive')),
        )
        self.assertContains(response, '<option value="active" selected>Active</option>', html=True)

    def test_the_status_links_are_gone_and_the_buttons_trade_places(self):
        response = self._lookup()

        content = response.content.decode()
        self.assertNotIn('aria-current', content)
        self.assertNotIn('status=active', content)
        self.assertNotIn('status=inactive', content)
        self.assertNotIn('type="hidden"', content[content.index('<form'):content.index('</form>')])
        # "Set to today" is in the card, "Show places" follows the card.
        self.assertLess(content.index('Set to today'), content.index('</form>'))
        self.assertGreater(content.index('Show places'), content.index('</form>'))
        self.assertNotIn('switch', response.context)

    def test_show_places_submits_the_lookup_form_from_outside_it(self):
        response = self._lookup()

        form_id = re.search(r'<form id="([^"]+)" method="get"', response.content.decode())[1]
        self.assertRegex(
            response.content.decode(),
            rf'<button[^>]*type="submit"[^>]*form="{form_id}"[^>]*>\s*Show places',
        )

    def test_the_old_query_with_date_and_status_still_filters(self):
        self._status_history()

        response = self.client.get(
            f'{reverse("places_lookup")}?status=active&date_0=7&date_1=1&date_2=2025',
        )

        self.assertEqual(self._names(response), ['Bank'])

    def test_a_saver_without_places_is_told_so_with_a_link_to_add_one(self):
        response = self._lookup()

        self.assertContains(response, 'You have no places yet.')
        self.assertContains(response, f'href="{reverse("goal_place_create")}"')

    def test_a_date_before_the_first_opening_is_not_told_there_are_no_places(self):
        make_place(self.saver, 'Bank')

        response = self._lookup(**date_params(1, 1, 1999))

        self.assertContains(response, 'No places match this filter.')
        self.assertNotContains(response, 'You have no places yet.')

    def test_places_are_listed_in_creation_order(self):
        make_place(self.saver, 'Zebra')
        make_place(self.saver, 'Apple')

        response = self._lookup()

        self.assertEqual(self._names(response), ['Zebra', 'Apple'])

    def test_filtered_out_places_give_the_no_match_message(self):
        make_place(self.saver, 'Bank')

        response = self._lookup(status='inactive')

        self.assertContains(response, 'No places match this filter.')
        self.assertNotContains(response, 'You have no places yet.')

    def test_other_savers_places_are_not_listed(self):
        make_place(self.saver, 'Mine')
        other = User.objects.create_user(username='lookup-other', password='unused')
        make_place(other, 'Theirs')

        response = self._lookup()

        self.assertEqual(self._names(response), ['Mine'])
        self.assertNotContains(response, 'Theirs')

    def test_retire_and_reactivate_links_lead_to_their_confirmation_pages(self):
        empty = make_place(self.saver, 'Wallet')
        old = make_place(self.saver, 'Old card')
        retire_place(self.saver, old.pk, polish(2, 9))

        response = self._lookup()

        retire_url = reverse('place_retire', args=[empty.pk])
        reactivate_url = reverse('place_reactivate', args=[old.pk])
        self.assertContains(response, f'href="{retire_url}"')
        self.assertContains(response, f'href="{reactivate_url}"')
        self.assertEqual(self.client.get(retire_url).status_code, 200)
        self.assertEqual(self.client.get(reactivate_url).status_code, 200)

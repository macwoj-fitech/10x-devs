from datetime import datetime, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import Resolver404, resolve, reverse
from django.utils import timezone

from ledger import goals
from ledger.accounts import delete_saver_account
from ledger.goals import (
    ENTRY_TIME_ZONE,
    DepositTimeInFuture,
    EntryTimeTooEarly,
    GoalNotEmpty,
    GoalNotFound,
    MovementRejected,
    close_goal,
    goals_with_balances,
)
from ledger.models import Goal, Transaction
from ledger.tests.support import (
    apply_fee,
    apply_interest,
    apply_movements,
    create_goal,
    fixture_now,
    make_place,
)

User = get_user_model()


def _time_parts(when):
    """POST data for the entry-time widget, from a datetime already in Polish time."""
    parts = (when.day, when.month, when.year, when.hour, when.minute)
    return {f'occurred_at_{index}': value for index, value in enumerate(parts)}


def _now_parts():
    return _time_parts(fixture_now().astimezone(ENTRY_TIME_ZONE))


LONG_AGO = datetime(2000, 1, 1, tzinfo=ENTRY_TIME_ZONE)


def _set_created_at(goal, when):
    """Pin the goal's creation time, so a test can close a goal before or after it."""
    Goal.objects.filter(pk=goal.pk).update(created_at=when)


class CloseGoalTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='close-saver', password='unused')
        self.other = User.objects.create_user(username='close-other', password='unused')

    def _funded_then_emptied(self, name, amount_minor):
        goal = create_goal(self.saver, name, amount_minor)
        apply_movements(self.saver, deposits={}, withdrawals={goal.pk: amount_minor})
        return goal

    def _deposit(self, goal, place, when, amount_minor):
        goals.apply_movements(
            self.saver, {goal.pk: goals.Movement(place.pk, amount_minor)}, {}, occurred_at=when,
        )

    def _withdraw(self, goal, place, when, amount_minor):
        goals.apply_movements(
            self.saver, {}, {goal.pk: goals.Movement(place.pk, amount_minor)}, occurred_at=when,
        )

    def test_closes_a_goal_whose_money_moved_through_several_places_back_to_zero(self):
        bank = make_place(self.saver, 'Bank')
        cash = make_place(self.saver, 'Cash')
        goal = create_goal(self.saver, 'Trip', 500, place=bank)
        now = fixture_now()
        goals.apply_movements(
            self.saver,
            {goal.pk: goals.Movement(cash.pk, 300)},
            {goal.pk: goals.Movement(bank.pk, 500)},
            now - timedelta(minutes=2),
        )
        goals.apply_movements(
            self.saver, {}, {goal.pk: goals.Movement(cash.pk, 300)},
            now - timedelta(minutes=1),
        )

        closed = close_goal(self.saver, goal.pk, now)

        self.assertIsNotNone(closed.closed_at)

    def test_closes_zero_balance_goal_without_history(self):
        goal = create_goal(self.saver, 'Empty', 0)

        closed = close_goal(self.saver, goal.pk, fixture_now())

        closed.refresh_from_db()
        self.assertIsNotNone(closed.closed_at)
        self.assertTrue(closed.name.startswith('Empty (closed on '))

    def test_a_typed_time_is_stored_as_closed_at_on_a_goal_without_entries(self):
        goal = create_goal(self.saver, 'Typed', 0)
        _set_created_at(goal, LONG_AGO)
        chosen = datetime(2010, 6, 1, 9, 30, tzinfo=ENTRY_TIME_ZONE)

        close_goal(self.saver, goal.pk, occurred_at=chosen)

        self.assertEqual(Goal.objects.get(pk=goal.pk).closed_at, chosen)

    def test_a_closing_time_before_the_goal_was_created_is_refused_and_leaves_it_open(self):
        goal = create_goal(self.saver, 'Newborn', 0)
        _set_created_at(goal, datetime(2025, 5, 10, 12, 0, tzinfo=ENTRY_TIME_ZONE))

        with self.assertRaises(EntryTimeTooEarly) as refused:
            close_goal(
                self.saver,
                goal.pk,
                occurred_at=datetime(2025, 5, 10, 11, 59, tzinfo=ENTRY_TIME_ZONE),
            )
        self.assertEqual(
            refused.exception.bound, datetime(2025, 5, 10, 12, 0, tzinfo=ENTRY_TIME_ZONE),
        )
        self.assertEqual(refused.exception.reason, 'Newborn was created then')

        goal.refresh_from_db()
        self.assertIsNone(goal.closed_at)
        self.assertEqual(goal.name, 'Newborn')

    def test_a_closing_time_needs_the_minute_after_the_creation_minute(self):
        goal = create_goal(self.saver, 'Minute', 0)
        _set_created_at(goal, datetime(2025, 5, 10, 12, 0, 45, tzinfo=ENTRY_TIME_ZONE))
        same_minute = datetime(2025, 5, 10, 12, 0, tzinfo=ENTRY_TIME_ZONE)
        next_minute = datetime(2025, 5, 10, 12, 1, tzinfo=ENTRY_TIME_ZONE)

        with self.assertRaises(EntryTimeTooEarly):
            close_goal(self.saver, goal.pk, occurred_at=same_minute)
        close_goal(self.saver, goal.pk, occurred_at=next_minute)

        self.assertEqual(Goal.objects.get(pk=goal.pk).closed_at, next_minute)

    def test_a_closing_time_in_the_future_is_refused_and_leaves_the_goal_open(self):
        goal = create_goal(self.saver, 'Later', 0)

        with self.assertRaises(DepositTimeInFuture):
            close_goal(self.saver, goal.pk, occurred_at=timezone.now() + timedelta(hours=1))

        goal.refresh_from_db()
        self.assertIsNone(goal.closed_at)
        self.assertEqual(goal.name, 'Later')

    def test_zero_window_closing_time_is_refused_until_a_minute_after_the_last_entry(self):
        bank = make_place(self.saver, 'Bank')
        goal = create_goal(self.saver, 'Window', 0)
        _set_created_at(goal, LONG_AGO)
        self._deposit(goal, bank, datetime(2025, 1, 5, 10, 0, tzinfo=ENTRY_TIME_ZONE), 100)
        self._withdraw(goal, bank, datetime(2025, 1, 6, 10, 0, tzinfo=ENTRY_TIME_ZONE), 100)

        for too_early in (
            datetime(2025, 1, 4, 10, 0, tzinfo=ENTRY_TIME_ZONE),
            datetime(2025, 1, 5, 12, 0, tzinfo=ENTRY_TIME_ZONE),
            datetime(2025, 1, 6, 10, 0, tzinfo=ENTRY_TIME_ZONE),
        ):
            with self.assertRaises(EntryTimeTooEarly):
                close_goal(self.saver, goal.pk, occurred_at=too_early)
        goal.refresh_from_db()
        self.assertIsNone(goal.closed_at)

        after_last_entry = datetime(2025, 1, 6, 10, 1, tzinfo=ENTRY_TIME_ZONE)
        close_goal(self.saver, goal.pk, occurred_at=after_last_entry)
        self.assertEqual(Goal.objects.get(pk=goal.pk).closed_at, after_last_entry)

    def test_the_bound_is_the_latest_entry_by_time_across_places_not_by_recording_order(self):
        bank = make_place(self.saver, 'Bank')
        cash = make_place(self.saver, 'Cash')
        goal = create_goal(self.saver, 'Ordered', 0)
        _set_created_at(goal, LONG_AGO)
        self._deposit(goal, bank, datetime(2025, 1, 5, 10, 0, tzinfo=ENTRY_TIME_ZONE), 100)
        self._withdraw(goal, bank, datetime(2025, 1, 6, 10, 0, tzinfo=ENTRY_TIME_ZONE), 100)
        # Recorded last but dated before the bank entries, so it must not set the bound.
        self._deposit(goal, cash, datetime(2025, 1, 3, 10, 0, tzinfo=ENTRY_TIME_ZONE), 50)
        self._withdraw(goal, cash, datetime(2025, 1, 3, 10, 1, tzinfo=ENTRY_TIME_ZONE), 50)

        with self.assertRaises(EntryTimeTooEarly):
            close_goal(
                self.saver,
                goal.pk,
                occurred_at=datetime(2025, 1, 4, 10, 0, tzinfo=ENTRY_TIME_ZONE),
            )
        close_goal(
            self.saver, goal.pk, occurred_at=datetime(2025, 1, 6, 10, 1, tzinfo=ENTRY_TIME_ZONE),
        )

        self.assertIsNotNone(Goal.objects.get(pk=goal.pk).closed_at)

    def test_renamed_name_contains_original_name_and_polish_date_of_closing_time(self):
        goal = create_goal(self.saver, 'Holiday', 0)
        _set_created_at(goal, LONG_AGO)

        # 00:30 in Warsaw on 10 March is still 9 March in UTC.
        closed = close_goal(
            self.saver, goal.pk, occurred_at=datetime(2025, 3, 10, 0, 30, tzinfo=ENTRY_TIME_ZONE),
        )

        self.assertEqual(closed.name, 'Holiday (closed on 2025-03-10)')

    def test_non_zero_goal_is_refused_and_unchanged(self):
        goal = create_goal(self.saver, 'Savings', 1500)

        with self.assertRaises(GoalNotEmpty) as ctx:
            close_goal(self.saver, goal.pk, fixture_now())

        self.assertEqual(ctx.exception.balance_minor, 1500)
        goal.refresh_from_db()
        self.assertIsNone(goal.closed_at)
        self.assertEqual(goal.name, 'Savings')

    def test_missing_other_savers_and_already_closed_goals_are_not_found(self):
        theirs = create_goal(self.other, 'Theirs', 0)
        mine = create_goal(self.saver, 'Mine', 0)
        close_goal(self.saver, mine.pk, fixture_now())

        with self.assertRaises(GoalNotFound):
            close_goal(self.saver, 999999, fixture_now())
        with self.assertRaises(GoalNotFound):
            close_goal(self.saver, theirs.pk, fixture_now())
        with self.assertRaises(GoalNotFound):
            close_goal(self.saver, mine.pk, fixture_now())

    def test_same_day_collision_gets_a_counter(self):
        closing_time = datetime(2025, 11, 30, 12, 0, tzinfo=ENTRY_TIME_ZONE)
        first = create_goal(self.saver, 'Trip', 0)
        _set_created_at(first, LONG_AGO)
        close_goal(self.saver, first.pk, occurred_at=closing_time)
        second = create_goal(self.saver, 'Trip', 0)
        _set_created_at(second, LONG_AGO)

        closed = close_goal(self.saver, second.pk, occurred_at=closing_time)

        self.assertEqual(closed.name, 'Trip (closed on 2025-11-30) (2)')

    def test_keeps_transactions_of_closed_goal(self):
        goal = self._funded_then_emptied('Trip', 5000)
        self.assertEqual(Transaction.objects.filter(goal=goal).count(), 2)

        close_goal(self.saver, goal.pk, fixture_now())

        self.assertTrue(Goal.objects.filter(pk=goal.pk).exists())
        self.assertEqual(Transaction.objects.filter(goal=goal).count(), 2)

    def test_closing_frees_the_original_name_for_create_goal(self):
        goal = create_goal(self.saver, 'Reuse', 0)
        close_goal(self.saver, goal.pk, fixture_now())

        recreated = create_goal(self.saver, 'Reuse', 0)

        self.assertEqual(recreated.name, 'Reuse')

    def test_hundred_character_name_closes_without_error(self):
        long_name = 'x' * 100
        goal = create_goal(self.saver, long_name, 0)

        closed = close_goal(self.saver, goal.pk, fixture_now())

        self.assertTrue(closed.name.startswith(long_name + ' (closed on '))

    def test_closed_goal_is_excluded_from_balances_listing(self):
        active = create_goal(self.saver, 'Active', 100)
        closed = create_goal(self.saver, 'Closing', 0)
        close_goal(self.saver, closed.pk, fixture_now())

        listed = [goal.pk for goal in goals_with_balances(self.saver)]

        self.assertEqual(listed, [active.pk])

    def test_deposit_and_withdrawal_to_closed_goal_are_unknown(self):
        goal = create_goal(self.saver, 'Gone', 0)
        close_goal(self.saver, goal.pk, fixture_now())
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
        close_goal(self.saver, closed.pk, fixture_now())

        entry = apply_interest(self.saver, 300)

        rows = dict(entry.transactions.values_list('goal_id', 'amount_minor'))
        self.assertEqual(rows, {first.pk: 100, second.pk: 200})

    def test_fee_split_skips_closed_goal_and_sums_exactly(self):
        first = create_goal(self.saver, 'First', 1000)
        second = create_goal(self.saver, 'Second', 2000)
        closed = create_goal(self.saver, 'Closing', 0)
        close_goal(self.saver, closed.pk, fixture_now())

        entry = apply_fee(self.saver, 300)

        rows = dict(entry.transactions.values_list('goal_id', 'amount_minor'))
        self.assertEqual(rows, {first.pk: -100, second.pk: -200})

    def test_closed_goal_is_removed_with_its_saver(self):
        goal = self._funded_then_emptied('Old', 700)
        close_goal(self.saver, goal.pk, fixture_now())

        delete_saver_account(self.saver)

        self.assertFalse(Goal.objects.filter(pk=goal.pk).exists())
        self.assertFalse(Transaction.objects.filter(goal_id=goal.pk).exists())

    def test_failed_rename_write_leaves_goal_open(self):
        goal = create_goal(self.saver, 'Fragile', 0)

        with patch.object(Goal, 'save', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                close_goal(self.saver, goal.pk, fixture_now())

        goal.refresh_from_db()
        self.assertIsNone(goal.closed_at)
        self.assertEqual(goal.name, 'Fragile')


class CloseGoalViewTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='close-view-saver', password='unused')
        self.other = User.objects.create_user(username='close-view-other', password='unused')
        self.client.force_login(self.saver)

    def _url(self, goal_pk):
        return reverse('goal_close', args=[goal_pk])

    def test_get_shows_name_and_transaction_count_and_closes_nothing(self):
        goal = create_goal(self.saver, 'Holiday', 900)
        apply_movements(self.saver, deposits={}, withdrawals={goal.pk: 900})

        response = self.client.get(self._url(goal.pk))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Holiday')
        self.assertContains(response, '2 transactions')
        self.assertContains(response, '>Close</button>')
        self.assertContains(response, 'Back to goals')
        self.assertIsNone(Goal.objects.get(pk=goal.pk).closed_at)

    def test_post_closes_zero_balance_goal_and_redirects_home_with_a_notice(self):
        goal = create_goal(self.saver, 'Done', 0)

        response = self.client.post(self._url(goal.pk), _now_parts(), follow=True)

        self.assertRedirects(response, reverse('home'))
        self.assertContains(response, 'Goal closed.')
        self.assertIsNotNone(Goal.objects.get(pk=goal.pk).closed_at)

    def test_post_on_non_zero_goal_refuses_and_closes_nothing(self):
        goal = create_goal(self.saver, 'Still funded', 4200)

        response = self.client.post(self._url(goal.pk), _now_parts())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Only goals with a zero balance can be closed.')
        self.assertNotContains(response, '>Close</button>')
        goal.refresh_from_db()
        self.assertIsNone(goal.closed_at)
        self.assertEqual(Transaction.objects.filter(goal=goal).count(), 1)

    def test_get_on_non_zero_goal_shows_refusal_without_close_button(self):
        goal = create_goal(self.saver, 'Funded', 4200)

        response = self.client.get(self._url(goal.pk))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Only goals with a zero balance can be closed.')
        self.assertNotContains(response, '>Close</button>')

    def test_the_closing_time_field_is_shown_only_for_a_zero_balance(self):
        funded = create_goal(self.saver, 'Funded', 900)
        empty = create_goal(self.saver, 'Empty', 0)

        self.assertNotContains(self.client.get(self._url(funded.pk)), 'Closing date and time')
        self.assertContains(
            self.client.get(self._url(empty.pk)),
            'Closing date and time',
        )

    def test_a_typed_time_closes_the_goal_at_that_time(self):
        goal = create_goal(self.saver, 'Typed', 0)
        _set_created_at(goal, LONG_AGO)
        chosen = datetime(2010, 6, 1, 9, 30, tzinfo=ENTRY_TIME_ZONE)

        response = self.client.post(self._url(goal.pk), _time_parts(chosen), follow=True)

        self.assertContains(response, 'Goal closed.')
        self.assertEqual(Goal.objects.get(pk=goal.pk).closed_at, chosen)

    def test_a_blank_time_is_refused_on_the_time_field_and_closes_nothing(self):
        goal = create_goal(self.saver, 'Blank', 0)

        response = self.client.post(self._url(goal.pk))

        self.assertContains(response, 'Enter the date and time.')
        self.assertIsNone(Goal.objects.get(pk=goal.pk).closed_at)

    def test_a_partly_filled_time_is_refused_with_the_incomplete_message(self):
        goal = create_goal(self.saver, 'Partial', 0)
        parts = _now_parts()
        parts['occurred_at_4'] = ''

        response = self.client.post(self._url(goal.pk), parts)

        self.assertContains(response, 'Enter the full date and time.')
        self.assertIsNone(Goal.objects.get(pk=goal.pk).closed_at)

    def test_a_time_before_the_goal_was_created_is_refused_on_the_time_field(self):
        goal = create_goal(self.saver, 'Newborn', 0)
        _set_created_at(goal, datetime(2025, 5, 10, 12, 0, tzinfo=ENTRY_TIME_ZONE))

        response = self.client.post(
            self._url(goal.pk), _time_parts(datetime(2025, 5, 10, 11, 59, tzinfo=ENTRY_TIME_ZONE)),
        )

        self.assertContains(
            response, 'Enter a time after 10-05-2025 12:00: Newborn was created then.',
        )
        self.assertIsNone(Goal.objects.get(pk=goal.pk).closed_at)

    def test_a_future_closing_time_is_refused_on_the_time_field_and_closes_nothing(self):
        goal = create_goal(self.saver, 'Soon', 0)
        later = timezone.now().astimezone(ENTRY_TIME_ZONE) + timedelta(days=2)

        response = self.client.post(self._url(goal.pk), _time_parts(later))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The time cannot be in the future. It is now ')
        self.assertContains(response, '>Close</button>')
        self.assertIsNone(Goal.objects.get(pk=goal.pk).closed_at)

    def test_a_time_before_the_latest_entry_is_refused_on_the_time_field(self):
        bank = make_place(self.saver, 'Bank')
        goal = create_goal(self.saver, 'Holiday', 0)
        goals.apply_movements(
            self.saver,
            {goal.pk: goals.Movement(bank.pk, 100)},
            {},
            occurred_at=datetime(2025, 1, 5, 10, 0, tzinfo=ENTRY_TIME_ZONE),
        )
        goals.apply_movements(
            self.saver,
            {},
            {goal.pk: goals.Movement(bank.pk, 100)},
            occurred_at=datetime(2025, 1, 6, 10, 0, tzinfo=ENTRY_TIME_ZONE),
        )

        response = self.client.post(
            self._url(goal.pk), _time_parts(datetime(2025, 1, 5, 9, 0, tzinfo=ENTRY_TIME_ZONE)),
        )

        self.assertContains(
            response,
            'Enter a time after 06-01-2025 10:00: the latest entry of Holiday is then.',
        )
        self.assertIsNone(Goal.objects.get(pk=goal.pk).closed_at)

    def test_missing_goal_returns_404_for_get_and_post(self):
        self.assertEqual(self.client.get(self._url(999999)).status_code, 404)
        self.assertEqual(self.client.post(self._url(999999)).status_code, 404)

    def test_another_savers_goal_returns_404_and_writes_nothing(self):
        goal = create_goal(self.other, 'Theirs', 0)

        self.assertEqual(self.client.get(self._url(goal.pk)).status_code, 404)
        self.assertEqual(self.client.post(self._url(goal.pk)).status_code, 404)
        goal.refresh_from_db()
        self.assertIsNone(goal.closed_at)

    def test_already_closed_goal_returns_404_and_keeps_its_closed_name(self):
        goal = create_goal(self.saver, 'Old', 0)
        close_goal(self.saver, goal.pk, fixture_now())
        closed_name = Goal.objects.get(pk=goal.pk).name

        self.assertEqual(self.client.get(self._url(goal.pk)).status_code, 404)
        self.assertEqual(self.client.post(self._url(goal.pk)).status_code, 404)
        self.assertEqual(Goal.objects.get(pk=goal.pk).name, closed_name)

    def test_the_old_delete_path_no_longer_resolves(self):
        with self.assertRaises(Resolver404):
            resolve('/goals/1/delete/')

    def test_anonymous_get_and_post_redirect_to_login(self):
        goal = create_goal(self.saver, 'Anon', 0)
        self.client.logout()

        for response in (self.client.get(self._url(goal.pk)), self.client.post(self._url(goal.pk))):
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse('login'), response['Location'])
        goal.refresh_from_db()
        self.assertIsNone(goal.closed_at)

    def test_stale_movement_for_a_goal_closed_in_between_is_refused_and_records_nothing(self):
        bank = make_place(self.saver, 'Bank')
        goal = create_goal(self.saver, 'Stale', 0)
        # The money page was loaded before the close, so the POST sees the goal as still active.
        stale_goals = goals_with_balances(self.saver)
        close_goal(self.saver, goal.pk, fixture_now())
        before = Transaction.objects.count()

        with patch('ledger.views.goals_with_balances', return_value=stale_goals):
            response = self.client.post(
                reverse('movements'),
                {
                    'goal': goal.pk,
                    'action': 'deposit',
                    'amount': '10',
                    'place': bank.pk,
                    **_now_parts(),
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Unknown goal.')
        self.assertEqual(Transaction.objects.count(), before)

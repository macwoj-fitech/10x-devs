"""Entry-time rules: the same-minute deposit/withdrawal refusal and the binding-bound messages."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from ledger import goals
from ledger.forms import ENTRY_TIME_ZONE
from ledger.goals import (
    DepositTimeInFuture,
    EntryTimeTaken,
    EntryTimeTooEarly,
    Movement,
    close_goal,
)
from ledger.models import Transaction
from ledger.places import reactivate_place, retire_place
from ledger.tests.support import create_goal, make_place, time_fields

User = get_user_model()


def at(hour: int, minute: int = 0, day: int = 2) -> datetime:
    """A past Polish-local minute on 2025-01-<day>."""
    return datetime(2025, 1, day, hour, minute, tzinfo=ENTRY_TIME_ZONE)


def deposit(saver, goal, place, when, amount=100):
    goals.apply_movements(saver, {goal.pk: Movement(place.pk, amount)}, {}, when)


def withdraw(saver, goal, place, when, amount=100):
    goals.apply_movements(saver, {}, {goal.pk: Movement(place.pk, amount)}, when)


class MixedKindMinuteTests(TestCase):
    """A deposit and a withdrawal in one place may not share a minute; same kinds may."""

    def setUp(self):
        self.saver = User.objects.create_user(username='kind-saver', password='unused')
        self.bank = make_place(self.saver, 'Bank A')
        self.cash = make_place(self.saver, 'Cash')
        self.one = create_goal(self.saver, 'Goal 1', 0, created_at=at(8))
        self.two = create_goal(self.saver, 'Goal 2', 0, created_at=at(8))
        deposit(self.saver, self.one, self.bank, at(10))
        withdraw(self.saver, self.one, self.bank, at(11), 40)

    def test_another_goal_is_refused_at_the_minute_of_a_withdrawal_and_accepted_the_next(self):
        with self.assertRaises(EntryTimeTaken) as refused:
            deposit(self.saver, self.two, self.bank, at(11))

        self.assertEqual(refused.exception.at, at(11))
        self.assertEqual(refused.exception.existing_kind, 'withdrawal')
        self.assertEqual(refused.exception.place_name, 'Bank A')
        self.assertFalse(Transaction.objects.filter(goal=self.two).exists())

        deposit(self.saver, self.two, self.bank, at(11, 1))
        self.assertEqual(Transaction.objects.filter(goal=self.two).count(), 1)

    def test_a_withdrawal_is_refused_at_the_minute_of_another_goals_deposit(self):
        with self.assertRaises(EntryTimeTaken) as refused:
            withdraw(self.saver, self.two, self.bank, at(10), 1)

        self.assertEqual(refused.exception.existing_kind, 'deposit')
        self.assertEqual(refused.exception.place_name, 'Bank A')

    def test_two_deposits_or_two_withdrawals_can_share_a_minute(self):
        deposit(self.saver, self.two, self.bank, at(10))
        withdraw(self.saver, self.two, self.bank, at(11), 10)

        self.assertEqual(Transaction.objects.filter(occurred_at=at(10)).count(), 2)
        self.assertEqual(Transaction.objects.filter(occurred_at=at(11)).count(), 2)

    def test_the_minute_of_a_withdrawal_in_another_place_is_not_taken(self):
        # Goal 1 withdrew from Bank A at 11:00; a deposit into Cash at 11:00 is a separate place.
        deposit(self.saver, self.two, self.cash, at(11))

        self.assertEqual(Transaction.objects.filter(occurred_at=at(11)).count(), 2)

    def test_both_kinds_in_one_request_for_one_place_are_refused_and_write_nothing(self):
        before = Transaction.objects.count()

        with self.assertRaises(EntryTimeTaken) as refused:
            goals.apply_movements(
                self.saver,
                {self.two.pk: Movement(self.bank.pk, 100)},
                {self.one.pk: Movement(self.bank.pk, 10)},
                at(13),
            )

        self.assertEqual(refused.exception.place_name, 'Bank A')
        self.assertEqual(Transaction.objects.count(), before)

    def test_one_goal_depositing_and_withdrawing_in_one_place_in_one_request_is_refused(self):
        before = Transaction.objects.count()

        with self.assertRaises(EntryTimeTaken):
            goals.apply_movements(
                self.saver,
                {self.two.pk: Movement(self.bank.pk, 100)},
                {self.two.pk: Movement(self.bank.pk, 10)},
                at(13),
            )

        self.assertEqual(Transaction.objects.count(), before)

    def test_both_kinds_in_one_request_for_different_places_are_fine(self):
        deposit(self.saver, self.two, self.cash, at(9), 50)

        goals.apply_movements(
            self.saver,
            {self.two.pk: Movement(self.bank.pk, 100)},
            {self.two.pk: Movement(self.cash.pk, 10)},
            at(13),
        )

        self.assertEqual(Transaction.objects.filter(occurred_at=at(13)).count(), 2)

    def test_the_same_goal_at_its_own_minute_is_too_early_not_taken(self):
        with self.assertRaises(EntryTimeTooEarly) as refused:
            deposit(self.saver, self.one, self.bank, at(11))

        self.assertEqual(refused.exception.bound, at(11))

    def test_an_interest_at_a_movements_minute_is_too_early_not_taken(self):
        with self.assertRaises(EntryTimeTooEarly):
            goals.apply_interest(self.saver, self.bank.pk, 5, at(11))

    def test_the_money_form_shows_the_taken_minute_and_accepts_the_next(self):
        self.client.force_login(self.saver)
        fields = {
            'goal': self.two.pk, 'action': 'deposit', 'amount': '1.00', 'place': self.bank.pk,
        }

        refused = self.client.post(reverse('movements'), {**fields, **time_fields(at(11))})
        accepted = self.client.post(reverse('movements'), {**fields, **time_fields(at(11, 1))})

        self.assertEqual(
            refused.context['movements_form'].errors['occurred_at'],
            [
                'A withdrawal from Bank A is already recorded at 02-01-2025 11:00. '
                'A deposit and a withdrawal in one place need different minutes.',
            ],
        )
        self.assertRedirects(accepted, reverse('money_change'), fetch_redirect_response=False)

    def test_a_taken_deposit_names_the_deposit_it_clashes_with(self):
        self.client.force_login(self.saver)
        fields = {
            'goal': self.two.pk, 'action': 'withdrawal', 'amount': '0.01', 'place': self.bank.pk,
        }

        refused = self.client.post(reverse('movements'), {**fields, **time_fields(at(10))})

        self.assertEqual(
            refused.context['movements_form'].errors['occurred_at'],
            [
                'A deposit into Bank A is already recorded at 02-01-2025 10:00. '
                'A deposit and a withdrawal in one place need different minutes.',
            ],
        )


class BindingBoundTests(TestCase):
    """The reported bound is the latest one that applies, not the first that fails."""

    def setUp(self):
        self.saver = User.objects.create_user(username='bound-saver', password='unused')
        self.client.force_login(self.saver)

    def test_a_reactivation_later_than_the_goal_creation_is_the_reported_bound(self):
        bank = make_place(self.saver, 'Bank A', opened_at=at(8, day=1))
        retire_place(self.saver, bank.pk, at(9, day=1))
        reactivate_place(self.saver, bank.pk, at(11))
        trip = create_goal(self.saver, 'Trip', 0, created_at=at(10))

        with self.assertRaises(EntryTimeTooEarly) as refused:
            deposit(self.saver, trip, bank, at(9))

        self.assertEqual(refused.exception.bound, at(11))
        self.assertEqual(refused.exception.reason, 'Bank A was reactivated then')

        response = self.client.post(
            reverse('movements'),
            {
                'goal': trip.pk, 'action': 'deposit', 'amount': '1.00', 'place': bank.pk,
                **time_fields(at(9)),
            },
        )
        self.assertEqual(
            response.context['movements_form'].errors['occurred_at'],
            ['Enter a time after 02-01-2025 11:00: Bank A was reactivated then.'],
        )
        deposit(self.saver, trip, bank, at(11, 1))

    def test_a_goal_creation_later_than_the_place_opening_is_the_reported_bound(self):
        bank = make_place(self.saver, 'Bank A', opened_at=at(8, day=1))
        trip = create_goal(self.saver, 'Trip', 0, created_at=at(12))

        for too_early in (at(9), at(12)):
            with self.subTest(at=too_early):
                with self.assertRaises(EntryTimeTooEarly) as refused:
                    deposit(self.saver, trip, bank, too_early)
                self.assertEqual(refused.exception.bound, at(12))
                self.assertEqual(refused.exception.reason, 'Trip was created then')

    def test_the_latest_of_goal_entry_and_place_interest_is_reported(self):
        bank = make_place(self.saver, 'Bank A', opened_at=at(8, day=1))
        trip = create_goal(self.saver, 'Trip', 0, created_at=at(8, day=1))
        deposit(self.saver, trip, bank, at(10))
        goals.apply_interest(self.saver, bank.pk, 5, at(12))

        with self.assertRaises(EntryTimeTooEarly) as refused:
            deposit(self.saver, trip, bank, at(9))
        self.assertEqual(refused.exception.bound, at(12))
        self.assertEqual(refused.exception.reason, 'the latest interest or fee in Bank A is then')

    def test_the_latest_entry_of_the_goal_is_reported_over_an_earlier_interest(self):
        bank = make_place(self.saver, 'Bank A', opened_at=at(8, day=1))
        trip = create_goal(self.saver, 'Trip', 0, created_at=at(8, day=1))
        deposit(self.saver, trip, bank, at(10))
        goals.apply_interest(self.saver, bank.pk, 5, at(11))
        deposit(self.saver, trip, bank, at(13))

        with self.assertRaises(EntryTimeTooEarly) as refused:
            withdraw(self.saver, trip, bank, at(9), 1)
        self.assertEqual(refused.exception.bound, at(13))
        self.assertEqual(refused.exception.reason, 'the latest entry of Trip in Bank A is then')

    def test_an_interest_reports_the_latest_entry_of_the_place(self):
        bank = make_place(self.saver, 'Bank A', opened_at=at(8, day=1))
        trip = create_goal(self.saver, 'Trip', 0, created_at=at(8, day=1))
        deposit(self.saver, trip, bank, at(10))

        with self.assertRaises(EntryTimeTooEarly) as refused:
            goals.apply_interest(self.saver, bank.pk, 5, at(9))
        self.assertEqual(refused.exception.bound, at(10))
        self.assertEqual(refused.exception.reason, 'the latest entry in Bank A is then')

    def test_the_interest_form_names_the_accepted_time(self):
        bank = make_place(self.saver, 'Bank A', opened_at=at(8, day=1))
        trip = create_goal(self.saver, 'Trip', 0, created_at=at(8, day=1))
        deposit(self.saver, trip, bank, at(10))

        response = self.client.post(
            reverse('entries'),
            {'entry_type': 'interest', 'amount': '0.50', 'place': bank.pk, **time_fields(at(9))},
        )

        self.assertEqual(
            response.context['entry_form'].errors['occurred_at'],
            ['Enter a time after 02-01-2025 10:00: the latest entry in Bank A is then.'],
        )


class CloseGoalBoundTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='close-saver', password='unused')
        self.bank = make_place(self.saver, 'Bank A', opened_at=at(8, day=1))

    def test_a_goal_without_entries_names_its_creation(self):
        goal = create_goal(self.saver, 'Holiday', 0, created_at=at(10))

        with self.assertRaises(EntryTimeTooEarly) as refused:
            close_goal(self.saver, goal.pk, at(9))

        self.assertEqual(refused.exception.bound, at(10))
        self.assertEqual(refused.exception.reason, 'Holiday was created then')

    def test_a_later_entry_is_reported_over_the_creation(self):
        goal = create_goal(self.saver, 'Holiday', 0, created_at=at(10))
        deposit(self.saver, goal, self.bank, at(12))
        withdraw(self.saver, goal, self.bank, at(13))

        with self.assertRaises(EntryTimeTooEarly) as refused:
            close_goal(self.saver, goal.pk, at(9))

        self.assertEqual(refused.exception.bound, at(13))
        self.assertEqual(refused.exception.reason, 'the latest entry of Holiday is then')
        close_goal(self.saver, goal.pk, at(13, 1))

    def test_the_close_form_names_the_accepted_time(self):
        self.client.force_login(self.saver)
        goal = create_goal(self.saver, 'Holiday', 0, created_at=at(10))
        deposit(self.saver, goal, self.bank, at(12))
        withdraw(self.saver, goal, self.bank, at(13))

        response = self.client.post(
            reverse('goal_close', args=[goal.pk]), time_fields(at(9), 'occurred_at'),
        )

        self.assertContains(
            response, 'Enter a time after 02-01-2025 13:00: the latest entry of Holiday is then.',
        )

    def test_an_already_closed_goal_is_not_found_rather_than_too_early(self):
        goal = create_goal(self.saver, 'Holiday', 0, created_at=at(10))
        close_goal(self.saver, goal.pk, at(11))

        with self.assertRaises(goals.GoalNotFound):
            close_goal(self.saver, goal.pk, at(9))


class RetireBoundTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='retire-saver', password='unused')
        self.client.force_login(self.saver)
        self.trip = create_goal(self.saver, 'Trip', 0, created_at=at(8, day=1))

    def test_the_last_status_event_is_reported_when_it_is_the_latest_bound(self):
        wallet = make_place(self.saver, 'Wallet', opened_at=at(9))
        deposit(self.saver, self.trip, wallet, at(10))
        withdraw(self.saver, self.trip, wallet, at(11))
        retire_place(self.saver, wallet.pk, at(12))
        reactivate_place(self.saver, wallet.pk, at(14))

        with self.assertRaises(EntryTimeTooEarly) as refused:
            retire_place(self.saver, wallet.pk, at(12, 30))

        self.assertEqual(refused.exception.bound, at(14))
        self.assertEqual(refused.exception.reason, 'Wallet was reactivated then')

    def test_a_later_entry_is_reported_over_the_last_status_event(self):
        wallet = make_place(self.saver, 'Wallet', opened_at=at(9))
        retire_place(self.saver, wallet.pk, at(10))
        reactivate_place(self.saver, wallet.pk, at(14))
        deposit(self.saver, self.trip, wallet, at(15))
        withdraw(self.saver, self.trip, wallet, at(16))

        with self.assertRaises(EntryTimeTooEarly) as refused:
            retire_place(self.saver, wallet.pk, at(13))

        self.assertEqual(refused.exception.bound, at(16))
        self.assertEqual(refused.exception.reason, 'the latest entry in Wallet is then')
        retire_place(self.saver, wallet.pk, at(16, 1))

    def test_reactivating_names_the_last_status_change(self):
        wallet = make_place(self.saver, 'Wallet', opened_at=at(9))
        retire_place(self.saver, wallet.pk, at(12))

        with self.assertRaises(EntryTimeTooEarly) as refused:
            reactivate_place(self.saver, wallet.pk, at(11))

        self.assertEqual(refused.exception.bound, at(12))
        self.assertEqual(refused.exception.reason, 'the last status change of Wallet is then')

    def test_the_retire_form_names_the_accepted_time(self):
        wallet = make_place(self.saver, 'Wallet', opened_at=at(9))
        deposit(self.saver, self.trip, wallet, at(10))
        withdraw(self.saver, self.trip, wallet, at(11))

        response = self.client.post(
            reverse('place_retire', args=[wallet.pk]), time_fields(at(10, 30)),
        )

        self.assertEqual(
            response.context['form'].errors['occurred_at'],
            ['Enter a time after 02-01-2025 11:00: the latest entry in Wallet is then.'],
        )

    def test_the_reactivate_form_names_the_accepted_time(self):
        wallet = make_place(self.saver, 'Wallet', opened_at=at(9))
        retire_place(self.saver, wallet.pk, at(12))

        response = self.client.post(
            reverse('place_reactivate', args=[wallet.pk]), time_fields(at(11)),
        )

        self.assertEqual(
            response.context['form'].errors['occurred_at'],
            ['Enter a time after 02-01-2025 12:00: the last status change of Wallet is then.'],
        )


class FutureTimeTests(TestCase):
    """A future time or date names the current time or today (Polish local time)."""

    # 16-12-2026 10:42:30 in Warsaw, winter time (UTC+1).
    FROZEN = datetime(2026, 12, 16, 9, 42, 30, tzinfo=UTC)

    def setUp(self):
        self.saver = User.objects.create_user(username='future-saver', password='unused')
        self.client.force_login(self.saver)

    def test_the_service_carries_the_current_minute(self):
        bank = make_place(self.saver, 'Bank A')
        trip = create_goal(self.saver, 'Trip', 0, created_at=at(8))

        with patch('django.utils.timezone.now', return_value=self.FROZEN):
            with self.assertRaises(DepositTimeInFuture) as refused:
                deposit(self.saver, trip, bank, self.FROZEN + timedelta(minutes=1))
            deposit(self.saver, trip, bank, self.FROZEN.replace(second=0))

        self.assertEqual(refused.exception.now, self.FROZEN.replace(second=0))

    def test_the_form_names_the_current_time(self):
        bank = make_place(self.saver, 'Bank A')
        trip = create_goal(self.saver, 'Trip', 0, created_at=at(8))

        with patch('django.utils.timezone.now', return_value=self.FROZEN):
            response = self.client.post(
                reverse('movements'),
                {
                    'goal': trip.pk, 'action': 'deposit', 'amount': '1.00', 'place': bank.pk,
                    **time_fields(self.FROZEN + timedelta(minutes=1)),
                },
            )

        self.assertEqual(
            response.context['movements_form'].errors['occurred_at'],
            ['The time cannot be in the future. It is now 16-12-2026 10:42.'],
        )

    def test_the_lookup_names_today(self):
        make_place(self.saver, 'Bank A')

        with patch('django.utils.timezone.now', return_value=self.FROZEN):
            response = self.client.get(
                reverse('places_lookup'), {'date_0': 17, 'date_1': 12, 'date_2': 2026},
            )

        self.assertContains(response, 'The date cannot be in the future. Today is 16-12-2026.')

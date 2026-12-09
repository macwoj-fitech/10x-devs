from datetime import UTC, datetime, timedelta
from importlib import import_module

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from ledger import goals
from ledger.goals import DepositTimeInFuture, EntryTimeTooEarly, create_goal
from ledger.models import Place, PlaceStatusEvent, Transaction
from ledger.places import (
    PlaceNotEmpty,
    PlaceNotFound,
    create_place,
    goal_place_balances,
    places_with_totals,
    reactivate_place,
    retire_place,
)
from ledger.tests.support import make_entry, make_place

User = get_user_model()
RUN_MINUTE = timezone.now().replace(second=0, microsecond=0)


def minutes_ago(days: float) -> datetime:
    # Pinned once per run so repeated calls agree even across a minute boundary. Despite the name,
    # the offset is in days; the instant is minute-aligned like a typed time.
    return RUN_MINUTE - timedelta(days=days)


class PlaceServiceTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='place-saver', password='unused')
        self.other = User.objects.create_user(username='place-other', password='unused')

    def _put_money(self, goal, place, amount_minor):
        make_entry(
            goal=goal, place=place, kind=Transaction.Kind.DEPOSIT, amount_minor=amount_minor,
        )

    def _events(self, place):
        return list(
            PlaceStatusEvent.objects.filter(place=place).values_list('kind', 'occurred_at'),
        )

    def test_name_is_unique_per_saver_ignoring_case_and_other_savers_may_reuse_it(self):
        create_place(self.saver, 'Bank')

        with self.assertRaises(IntegrityError), transaction.atomic():
            create_place(self.saver, 'BANK')
        create_place(self.other, 'Bank')

        self.assertEqual(len(places_with_totals(self.saver)), 1)
        self.assertEqual(len(places_with_totals(self.other)), 1)

    def test_retire_is_refused_while_any_goal_holds_money_in_the_place(self):
        place = create_place(self.saver, 'Wallet')
        create_goal(self.saver, 'Empty', 0)
        funded = create_goal(self.saver, 'Funded', 0)
        self._put_money(funded, place, 250)

        with self.assertRaises(PlaceNotEmpty) as ctx:
            retire_place(self.saver, place.pk)

        self.assertEqual(ctx.exception.total_minor, 250)
        place.refresh_from_db()
        self.assertIsNone(place.retired_at)

    def test_retire_at_zero_succeeds_then_a_second_retire_is_not_found(self):
        place = make_place(self.saver, 'Wallet')
        goal = create_goal(self.saver, 'Trip', 0)
        self._put_money(goal, place, 100)
        make_entry(
            goal=goal, place=place, kind=Transaction.Kind.WITHDRAWAL, amount_minor=-100,
        )

        retired = retire_place(self.saver, place.pk)

        self.assertIsNotNone(retired.retired_at)
        with self.assertRaises(PlaceNotFound):
            retire_place(self.saver, place.pk)

    def test_reactivate_restores_a_retired_place_and_refuses_an_active_one(self):
        place = create_place(self.saver, 'Savings jar', occurred_at=minutes_ago(3))
        retire_place(self.saver, place.pk, occurred_at=minutes_ago(2))

        reactivated = reactivate_place(self.saver, place.pk, occurred_at=minutes_ago(1))

        self.assertIsNone(reactivated.retired_at)
        with self.assertRaises(PlaceNotFound):
            reactivate_place(self.saver, place.pk)

    def test_create_writes_an_opened_event_at_the_entered_time_or_server_now(self):
        entered = create_place(self.saver, 'Bank', occurred_at=minutes_ago(3))
        blank = create_place(self.saver, 'Cash')

        self.assertEqual(self._events(entered), [('opened', minutes_ago(3))])
        kind, occurred_at = self._events(blank)[0]
        self.assertEqual(kind, 'opened')
        self.assertEqual(occurred_at.second, 0)
        self.assertLessEqual(occurred_at, timezone.now())

    def test_retire_and_reactivate_append_events_and_keep_retired_at_in_step(self):
        place = create_place(self.saver, 'Savings jar', occurred_at=minutes_ago(3))

        retire_place(self.saver, place.pk, occurred_at=minutes_ago(2))
        place.refresh_from_db()
        self.assertEqual(place.retired_at, minutes_ago(2))

        reactivate_place(self.saver, place.pk, occurred_at=minutes_ago(1))
        place.refresh_from_db()
        self.assertIsNone(place.retired_at)

        self.assertEqual(self._events(place), [
            ('opened', minutes_ago(3)),
            ('retired', minutes_ago(2)),
            ('reactivated', minutes_ago(1)),
        ])

    def test_a_status_time_equal_to_the_previous_event_is_refused_and_a_later_one_accepted(self):
        place = create_place(self.saver, 'Bank', occurred_at=minutes_ago(3))

        with self.assertRaises(EntryTimeTooEarly) as ctx:
            retire_place(self.saver, place.pk, occurred_at=minutes_ago(3))
        self.assertIn('Bank', str(ctx.exception))
        retire_place(self.saver, place.pk, occurred_at=minutes_ago(2))

        with self.assertRaises(EntryTimeTooEarly):
            reactivate_place(self.saver, place.pk, occurred_at=minutes_ago(2))
        reactivate_place(self.saver, place.pk, occurred_at=minutes_ago(1))

        self.assertEqual(len(self._events(place)), 3)

    def test_a_future_status_time_is_refused_and_writes_nothing(self):
        future = timezone.now() + timedelta(hours=1)
        place = create_place(self.saver, 'Bank', occurred_at=minutes_ago(3))
        retire_place(self.saver, place.pk, occurred_at=minutes_ago(2))

        with self.assertRaises(DepositTimeInFuture):
            create_place(self.saver, 'Later', occurred_at=future)
        with self.assertRaises(DepositTimeInFuture):
            reactivate_place(self.saver, place.pk, occurred_at=future)
        with self.assertRaises(DepositTimeInFuture):
            retire_place(self.saver, place.pk, occurred_at=future)

        self.assertFalse(Place.objects.filter(name='Later').exists())
        self.assertEqual(len(self._events(place)), 2)

    def test_retire_earlier_than_the_latest_entry_is_refused_and_equal_is_accepted(self):
        # Zero, then a deposit and a withdrawal back to zero: retiring between the first zero and
        # the deposit is refused, retiring at the withdrawal is accepted.
        place = create_place(self.saver, 'Wallet', occurred_at=minutes_ago(10))
        goal = create_goal(self.saver, 'Trip', 0)
        goals.apply_movements(
            self.saver, {goal.pk: goals.Movement(place.pk, 100)}, {},
            occurred_at=minutes_ago(8),
        )
        goals.apply_movements(
            self.saver, {}, {goal.pk: goals.Movement(place.pk, 100)},
            occurred_at=minutes_ago(7),
        )

        with self.assertRaises(EntryTimeTooEarly) as ctx:
            retire_place(self.saver, place.pk, occurred_at=minutes_ago(9))
        self.assertIn('Wallet', str(ctx.exception))
        place.refresh_from_db()
        self.assertIsNone(place.retired_at)

        retire_place(self.saver, place.pk, occurred_at=minutes_ago(7))
        place.refresh_from_db()
        self.assertEqual(place.retired_at, minutes_ago(7))

    def test_another_savers_place_is_not_found_for_retire_or_reactivate(self):
        theirs = create_place(self.other, 'Theirs')

        with self.assertRaises(PlaceNotFound):
            retire_place(self.saver, theirs.pk)
        with self.assertRaises(PlaceNotFound):
            reactivate_place(self.saver, theirs.pk)

        theirs.refresh_from_db()
        self.assertIsNone(theirs.retired_at)

    def test_balances_are_grouped_by_goal_and_place_and_totals_span_goals(self):
        bank = create_place(self.saver, 'Bank')
        cash = create_place(self.saver, 'Cash')
        holiday = create_goal(self.saver, 'Holiday', 0)
        car = create_goal(self.saver, 'Car', 0)
        self._put_money(holiday, bank, 300)
        self._put_money(holiday, cash, 50)
        self._put_money(car, bank, 120)
        other_goal = create_goal(self.other, 'Theirs', 0)
        self._put_money(other_goal, create_place(self.other, 'Their bank'), 999)

        balances = goal_place_balances(self.saver)

        self.assertEqual(balances, {
            (holiday.pk, bank.pk): 300,
            (holiday.pk, cash.pk): 50,
            (car.pk, bank.pk): 120,
        })
        totals = {place.name: place.total_minor for place in places_with_totals(self.saver)}
        self.assertEqual(totals, {'Bank': 420, 'Cash': 50})


class PlaceStatusBackfillTests(TestCase):
    """The 0010 data step, run against places that predate the status log."""

    def test_every_place_gets_an_opened_event_and_a_retired_place_a_retired_event(self):
        backfill = import_module(
            'ledger.migrations.0010_place_status_events',
        ).backfill_status_events
        saver = User.objects.create_user(username='backfill-saver', password='unused')
        active = make_place(saver, 'Active')
        retired = make_place(saver, 'Old')
        Place.objects.filter(pk=active.pk).update(
            created_at=datetime(2025, 3, 1, 10, 0, 30, tzinfo=UTC),
        )
        retired_at = datetime(2025, 6, 1, 8, 0, 20, tzinfo=UTC)
        Place.objects.filter(pk=retired.pk).update(
            created_at=datetime(2025, 2, 1, 9, 15, 40, tzinfo=UTC),
            retired_at=retired_at,
        )
        PlaceStatusEvent.objects.all().delete()

        backfill(apps, None)

        def events(place):
            return list(
                PlaceStatusEvent.objects.filter(place=place).values_list('kind', 'occurred_at'),
            )

        self.assertEqual(events(active), [
            ('opened', datetime(2025, 3, 1, 10, 0, tzinfo=UTC)),
        ])
        self.assertEqual(events(retired), [
            ('opened', datetime(2025, 2, 1, 9, 15, tzinfo=UTC)),
            ('retired', retired_at),
        ])
        retired.refresh_from_db()
        self.assertEqual(retired.retired_at, retired_at)

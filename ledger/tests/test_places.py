from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from ledger.goals import create_goal
from ledger.models import Transaction
from ledger.places import (
    PlaceNotEmpty,
    PlaceNotFound,
    create_place,
    goal_place_balances,
    places_with_totals,
    reactivate_place,
    retire_place,
)
from ledger.tests.support import make_entry

User = get_user_model()


class PlaceServiceTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='place-saver', password='unused')
        self.other = User.objects.create_user(username='place-other', password='unused')

    def _put_money(self, goal, place, amount_minor):
        make_entry(
            goal=goal, place=place, kind=Transaction.Kind.DEPOSIT, amount_minor=amount_minor,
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
        place = create_place(self.saver, 'Wallet')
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
        place = create_place(self.saver, 'Savings jar')
        retire_place(self.saver, place.pk)

        reactivated = reactivate_place(self.saver, place.pk)

        self.assertIsNone(reactivated.retired_at)
        with self.assertRaises(PlaceNotFound):
            reactivate_place(self.saver, place.pk)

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

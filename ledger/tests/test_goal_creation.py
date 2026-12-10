from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone

from ledger import goals
from ledger.forms import GoalForm
from ledger.goals import DepositTimeInFuture, GoalRejected, goals_with_balances
from ledger.models import Goal, Transaction
from ledger.places import retire_place
from ledger.tests.support import create_goal, make_place, time_fields

User = get_user_model()


class GoalFormTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='form-saver', password='unused')
        self.other = User.objects.create_user(username='form-other', password='unused')
        self.bank = make_place(self.saver, 'Bank')

    def _form(self, name='Holiday', starting_amount='', place=''):
        data = {
            'name': name, 'starting_amount': starting_amount, 'place': place, **time_fields(),
        }
        return GoalForm(data, saver=self.saver, places=[self.bank])

    def test_blank_and_whitespace_only_names_are_rejected(self):
        for name in ('', '   '):
            with self.subTest(name=name):
                self.assertIn('name', self._form(name=name).errors)

    def test_a_101_character_name_is_rejected(self):
        self.assertIn('name', self._form(name='a' * 101).errors)

    def test_a_trimmed_100_character_name_is_accepted(self):
        form = self._form(name='  ' + 'a' * 100 + '  ')

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['name'], 'a' * 100)

    def test_a_name_differing_only_by_case_is_rejected(self):
        Goal.objects.create(saver=self.saver, name='Holiday')

        form = self._form(name='holiday')

        self.assertFalse(form.is_valid())
        self.assertIn('You already have a goal with this name.', form.errors['name'])

    def test_the_same_name_is_accepted_for_a_different_saver(self):
        Goal.objects.create(saver=self.other, name='Holiday')

        self.assertTrue(self._form(name='Holiday').is_valid())

    def test_blank_or_zero_starting_amount_is_stored_as_zero(self):
        for amount in ('', '0'):
            with self.subTest(amount=amount):
                form = self._form(starting_amount=amount)

                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data['starting_amount'], 0)

    def test_a_decimal_starting_amount_is_stored_as_minor_units(self):
        form = self._form(starting_amount='12.50', place=str(self.bank.pk))

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['starting_amount'], 1250)

    def test_a_starting_amount_needs_a_place(self):
        form = self._form(starting_amount='12.50')

        self.assertFalse(form.is_valid())
        self.assertIn('place', form.errors)

    def test_a_place_outside_the_active_list_is_rejected(self):
        theirs = make_place(self.other, 'Theirs')

        form = self._form(starting_amount='12.50', place=str(theirs.pk))

        self.assertIn('place', form.errors)

    def test_invalid_starting_amounts_are_rejected(self):
        for amount in ('12.505', '-1', 'abc'):
            with self.subTest(amount=amount):
                self.assertIn('starting_amount', self._form(starting_amount=amount).errors)


class CreateGoalTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='service-saver', password='unused')

    def test_a_zero_starting_amount_creates_a_goal_without_transactions(self):
        goal = create_goal(self.saver, 'Holiday', 0)

        self.assertEqual(goal.transactions.count(), 0)
        self.assertEqual(Goal.objects.filter(saver=self.saver, name='Holiday').count(), 1)

    def test_a_starting_amount_is_recorded_as_one_deposit(self):
        goal = create_goal(self.saver, 'Holiday', 1250)

        deposit = goal.transactions.get()
        self.assertEqual(deposit.kind, Transaction.Kind.DEPOSIT)
        self.assertEqual(deposit.amount_minor, 1250)

    def test_a_failed_deposit_leaves_no_goal_behind(self):
        with mock.patch.object(Transaction.objects, 'create', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                create_goal(self.saver, 'Holiday', 1250)

        self.assertFalse(Goal.objects.filter(saver=self.saver).exists())

    def test_a_case_variant_of_an_existing_name_is_rejected_by_the_database(self):
        create_goal(self.saver, 'Holiday', 0)

        with self.assertRaises(IntegrityError):
            create_goal(self.saver, 'holiday', 0)

    def test_goals_with_balances_sums_only_this_savers_goals(self):
        other = User.objects.create_user(username='service-other', password='unused')
        create_goal(self.saver, 'Holiday', 1250)
        create_goal(self.saver, 'Car', 0)
        create_goal(other, 'Boat', 999)

        balances = {goal.name: goal.balance_minor for goal in goals_with_balances(self.saver)}

        self.assertEqual(balances, {'Holiday': 1250, 'Car': 0})


class PlacedGoalCreationTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='placed-goal-saver', password='unused')
        self.bank = make_place(self.saver, 'Bank')

    def test_a_starting_amount_without_a_place_creates_no_goal(self):
        with self.assertRaises(GoalRejected):
            goals.create_goal(self.saver, 'Holiday', 1250)

        self.assertFalse(Goal.objects.filter(saver=self.saver).exists())

    def test_a_retired_place_refuses_the_starting_amount_and_creates_no_goal(self):
        old = make_place(self.saver, 'Old')
        retire_place(self.saver, old.pk)

        with self.assertRaises(GoalRejected) as ctx:
            goals.create_goal(self.saver, 'Holiday', 1250, place_id=old.pk)

        self.assertEqual(str(ctx.exception), 'Old is retired.')
        self.assertFalse(Goal.objects.filter(saver=self.saver).exists())

    def test_a_saver_supplied_time_is_stored_on_the_starting_deposit(self):
        chosen = timezone.now() - timedelta(days=1)

        goal = goals.create_goal(
            self.saver, 'Holiday', 1250, place_id=self.bank.pk, occurred_at=chosen,
        )

        self.assertEqual(goal.transactions.get().occurred_at, chosen)

    def test_a_blank_time_stores_server_now_on_the_starting_deposit(self):
        before = timezone.now().replace(second=0, microsecond=0)

        goal = goals.create_goal(self.saver, 'Holiday', 1250, place_id=self.bank.pk)

        occurred_at = goal.transactions.get().occurred_at
        self.assertGreaterEqual(occurred_at, before)
        self.assertLessEqual(occurred_at, timezone.now())

    def test_a_future_time_is_refused_and_creates_no_goal(self):
        with self.assertRaises(DepositTimeInFuture):
            goals.create_goal(
                self.saver,
                'Holiday',
                1250,
                place_id=self.bank.pk,
                occurred_at=timezone.now() + timedelta(hours=1),
            )

        self.assertFalse(Goal.objects.filter(saver=self.saver).exists())

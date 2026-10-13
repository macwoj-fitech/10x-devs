from unittest import mock

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase

from ledger.forms import GoalForm
from ledger.goals import create_goal, goals_with_balances
from ledger.models import Goal, Transaction

User = get_user_model()


class GoalFormTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='form-saver', password='unused')
        self.other = User.objects.create_user(username='form-other', password='unused')

    def _form(self, name='Holiday', starting_amount=''):
        return GoalForm({'name': name, 'starting_amount': starting_amount}, saver=self.saver)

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
        form = self._form(starting_amount='12.50')

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['starting_amount'], 1250)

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

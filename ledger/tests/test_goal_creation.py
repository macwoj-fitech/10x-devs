from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase

from ledger import goals
from ledger.forms import GoalForm
from ledger.goals import DepositTimeInFuture, goals_with_balances
from ledger.models import Goal, Transaction
from ledger.tests.support import create_goal, fixture_now, time_fields

User = get_user_model()


class GoalFormTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='form-saver', password='unused')
        self.other = User.objects.create_user(username='form-other', password='unused')

    def _form(self, name='Holiday', with_time=True):
        data = {'name': name, **(time_fields(field='created_at') if with_time else {})}
        return GoalForm(data, saver=self.saver)

    def test_the_form_has_a_name_and_a_creation_time_only(self):
        self.assertEqual(list(self._form().fields), ['name', 'created_at'])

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
        create_goal(self.saver, 'Holiday')

        form = self._form(name='holiday')

        self.assertFalse(form.is_valid())
        self.assertIn('You already have a goal with this name.', form.errors['name'])

    def test_the_same_name_is_accepted_for_a_different_saver(self):
        create_goal(self.other, 'Holiday')

        self.assertTrue(self._form(name='Holiday').is_valid())

    def test_a_blank_creation_time_is_refused_on_the_field(self):
        form = self._form(with_time=False)

        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors['created_at'], ['Enter the date and time.'])


class CreateGoalTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='service-saver', password='unused')

    def test_a_goal_is_stored_with_the_typed_time_and_starts_at_zero_without_transactions(self):
        typed = fixture_now() - timedelta(days=3)

        goal = goals.create_goal(self.saver, 'Holiday', typed)

        goal.refresh_from_db()
        self.assertEqual(goal.created_at, typed)
        self.assertFalse(Transaction.objects.exists())
        [listed] = goals_with_balances(self.saver)
        self.assertEqual(listed.balance_minor, 0)

    def test_a_future_time_is_refused_and_creates_no_goal(self):
        with self.assertRaises(DepositTimeInFuture):
            goals.create_goal(self.saver, 'Holiday', fixture_now() + timedelta(hours=1))

        self.assertFalse(Goal.objects.filter(saver=self.saver).exists())

    def test_a_case_variant_of_an_existing_name_is_rejected_by_the_database(self):
        create_goal(self.saver, 'Holiday')

        with self.assertRaises(IntegrityError):
            create_goal(self.saver, 'holiday')

    def test_goals_with_balances_sums_only_this_savers_goals(self):
        other = User.objects.create_user(username='service-other', password='unused')
        create_goal(self.saver, 'Holiday', 1250)
        create_goal(self.saver, 'Car')
        create_goal(other, 'Boat', 999)

        balances = {goal.name: goal.balance_minor for goal in goals_with_balances(self.saver)}

        self.assertEqual(balances, {'Holiday': 1250, 'Car': 0})

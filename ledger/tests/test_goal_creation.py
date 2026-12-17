from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from ledger import goals
from ledger.forms import GoalForm
from ledger.goals import DepositTimeInFuture, goals_with_balances
from ledger.models import Goal, Place, PlaceStatusEvent, Transaction
from ledger.places import create_place, reactivate_place, retire_place
from ledger.tests.support import create_goal, fixture_now, make_place, time_fields

User = get_user_model()


class GoalFormTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='form-saver', password='unused')
        self.other = User.objects.create_user(username='form-other', password='unused')

    def _form(self, name='Holiday', with_time=True):
        data = {'name': name, **(time_fields(field='created_at') if with_time else {})}
        return GoalForm(data, saver=self.saver)

    def test_the_form_has_a_name_a_creation_time_and_an_optional_message_only(self):
        self.assertEqual(list(self._form().fields), ['name', 'created_at', 'message'])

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


class RequiredTimeServiceTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='required-saver', password='unused')

    def test_the_goal_and_place_services_have_no_default_time(self):
        place = make_place(self.saver, 'Bank')

        with self.assertRaises(TypeError):
            goals.create_goal(self.saver, 'Holiday')  # type: ignore[call-arg]
        with self.assertRaises(TypeError):
            create_place(self.saver, 'Cash')  # type: ignore[call-arg]
        with self.assertRaises(TypeError):
            retire_place(self.saver, place.pk)  # type: ignore[call-arg]
        with self.assertRaises(TypeError):
            reactivate_place(self.saver, place.pk)  # type: ignore[call-arg]

    def test_checked_entry_time_refuses_a_future_time_and_accepts_the_current_minute(self):
        with transaction.atomic():
            self.assertEqual(
                goals.checked_entry_time(self.saver, {}, fixture_now()), fixture_now(),
            )
            with self.assertRaises(DepositTimeInFuture):
                goals.checked_entry_time(self.saver, {}, fixture_now() + timedelta(minutes=1))


class GoalPlacePageTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='page-saver', password='unused')
        self.client.force_login(self.saver)
        self.url = reverse('goal_place_create')

    def _goal(self, name='Holiday', when=None, **extra):
        return self.client.post(
            self.url, {'name': name, **time_fields(when, field='created_at'), **extra},
        )

    def _place(self, name='Bank', when=None, **extra):
        data = {
            'place-name': name, **time_fields(when, field='place-occurred_at'),
            'add_place': '1', **extra,
        }
        return self.client.post(self.url, data)

    def test_the_page_shows_a_goal_form_and_a_place_form_each_with_its_own_button(self):
        response = self.client.get(self.url)

        self.assertContains(response, 'Create goal')
        self.assertContains(response, 'Add place')
        self.assertContains(response, 'Times are Polish local time.', count=1)
        self.assertContains(response, 'Creation date and time', count=2)
        self.assertEqual(response.content.decode().count('<form'), 2)

    def test_a_goal_is_created_on_the_new_page_and_no_place_is_added(self):
        response = self._goal()

        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.assertContains(self.client.get(self.url), 'Goal created.')
        self.assertTrue(Goal.objects.filter(saver=self.saver, name='Holiday').exists())
        self.assertFalse(Place.objects.filter(saver=self.saver).exists())

    def test_a_place_is_added_with_the_typed_time_and_no_goal_is_created(self):
        typed = fixture_now() - timedelta(days=2)

        response = self._place('Bank', typed)

        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.assertContains(self.client.get(self.url), 'Place added.')
        place = Place.objects.get(saver=self.saver, name='Bank')
        event = PlaceStatusEvent.objects.get(place=place)
        self.assertEqual((event.kind, event.occurred_at), ('opened', typed))
        self.assertFalse(Goal.objects.filter(saver=self.saver).exists())

    def test_a_blank_or_future_place_time_is_refused_on_the_time_field(self):
        blank = self.client.post(self.url, {'place-name': 'Bank', 'add_place': '1'})
        future = self._place('Bank', fixture_now() + timedelta(days=1))

        self.assertEqual(
            blank.context['place_form'].errors['occurred_at'], ['Enter the date and time.'],
        )
        (message,) = future.context['place_form'].errors['occurred_at']
        self.assertRegex(
            message,
            r'^The time cannot be in the future\. It is now \d{2}-\d{2}-\d{4} \d{2}:\d{2}\.$',
        )
        self.assertFalse(Place.objects.filter(saver=self.saver).exists())

    def test_a_place_name_differing_only_by_case_is_refused_on_the_name_field(self):
        make_place(self.saver, 'Bank')

        response = self._place('BANK')

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'You already have a place with this name.',
            response.context['place_form'].errors['name'],
        )
        self.assertEqual(Place.objects.filter(saver=self.saver).count(), 1)

    def test_a_failed_place_form_leaves_the_goal_form_untouched_and_vice_versa(self):
        failed_place = self._place('')
        failed_goal = self._goal('')

        self.assertFalse(failed_place.context['goal_form'].is_bound)
        self.assertIn('name', failed_place.context['place_form'].errors)
        self.assertFalse(failed_goal.context['place_form'].is_bound)
        self.assertIn('name', failed_goal.context['goal_form'].errors)
        self.assertFalse(Goal.objects.filter(saver=self.saver).exists())
        self.assertFalse(Place.objects.filter(saver=self.saver).exists())

    def test_the_old_goal_route_is_gone(self):
        self.assertEqual(self.client.get('/goals/new/').status_code, 404)

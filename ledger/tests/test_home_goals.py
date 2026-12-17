from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse

from ledger import goals
from ledger.admin_identity import sync_admin_account
from ledger.forms import GoalForm, PlaceForm
from ledger.goals import goals_with_balances
from ledger.models import Goal
from ledger.places import retire_place
from ledger.tests.support import (
    FIXTURE_OPENED_AT,
    create_goal,
    fixture_now,
    make_place,
    time_fields,
)
from ledger.tests.test_admin_http import SAVER_INITIAL_PASSWORD as SAVER_PASSWORD
from ledger.tests.test_admin_http import SAVER_USERNAME
from ledger.tests.test_admin_identity import TEST_PASSWORD, TEST_USERNAME

User = get_user_model()


@override_settings(
    ADMIN_USERNAME=TEST_USERNAME,
    ADMIN_PASSWORD=TEST_PASSWORD,
    SECURE_SSL_REDIRECT=False,
)
class HomeGoalsTests(TestCase):
    def setUp(self):
        User.objects.all().delete()
        sync_admin_account('default')
        self.saver = User.objects.create_user(username=SAVER_USERNAME, password=SAVER_PASSWORD)
        self.client.force_login(self.saver)
        self.bank = make_place(self.saver, 'Bank')

    def _post(self, name, when=None):
        return self.client.post(
            reverse('goal_place_create'), {'name': name, **time_fields(when, field='created_at')},
        )

    def test_the_home_page_lists_goals_without_money_or_creation_forms(self):
        create_goal(self.saver, 'Holiday', 1250)

        response = self.client.get(reverse('home'))

        self.assertContains(response, '<td>Holiday</td>')
        self.assertNotContains(response, f'action="{reverse("movements")}"')
        self.assertNotContains(response, f'action="{reverse("entries")}"')
        self.assertNotContains(response, 'name="name"')

    def test_a_new_saver_sees_the_empty_state_and_a_zero_total(self):
        response = self.client.get(reverse('home'))

        self.assertContains(response, 'You have no goals yet.')
        self.assertContains(response, 'Total: 0.00')

    def test_goals_show_their_balances_and_the_total(self):
        create_goal(self.saver, 'Holiday', 1250)
        create_goal(self.saver, 'Car', 300)

        response = self.client.get(reverse('home'))

        self.assertContains(response, '<td>Holiday</td>')
        self.assertContains(response, '<td>12.50</td>')
        self.assertContains(response, '<td>Car</td>')
        self.assertContains(response, '<td>3.00</td>')
        self.assertContains(response, 'Total: 15.50')
        self.assertNotContains(response, 'You have no goals yet.')

    def test_goals_are_listed_by_creation_time_then_id_not_by_recording_order(self):
        create_goal(self.saver, 'Second by time', created_at=datetime(2001, 1, 2, tzinfo=UTC))
        create_goal(self.saver, 'First by time', created_at=datetime(2001, 1, 1, tzinfo=UTC))
        create_goal(self.saver, 'Tie one', created_at=datetime(2001, 1, 3, tzinfo=UTC))
        create_goal(self.saver, 'Tie two', created_at=datetime(2001, 1, 3, tzinfo=UTC))

        names = [row['name'] for row in self.client.get(reverse('home')).context['goal_rows']]

        self.assertEqual(names, ['First by time', 'Second by time', 'Tie one', 'Tie two'])

    def test_a_valid_post_creates_the_goal_and_redirects_back_with_a_notice(self):
        response = self._post('Holiday')

        self.assertRedirects(response, reverse('goal_place_create'), fetch_redirect_response=False)
        [holiday] = goals_with_balances(self.saver)
        self.assertEqual(holiday.balance_minor, 0)
        self.assertContains(self.client.get(reverse('goal_place_create')), 'Goal created.')
        home = self.client.get(reverse('home'))
        self.assertContains(home, '<td>Holiday</td>')
        self.assertContains(home, '<td>0.00</td>')

    def test_an_invalid_post_shows_the_error_creates_nothing_and_keeps_existing_goals(self):
        create_goal(self.saver, 'Holiday', 1250)

        response = self._post('')

        self.assertEqual(response.status_code, 200)
        self.assertIn('name', response.context['goal_form'].errors)
        self.assertEqual(Goal.objects.filter(saver=self.saver).count(), 1)
        self.assertContains(self.client.get(reverse('home')), '<td>12.50</td>')

    def test_the_creation_page_renders_both_forms_and_a_back_link_to_goals(self):
        response = self.client.get(reverse('goal_place_create'))

        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.context['goal_form'], GoalForm)
        self.assertIsInstance(response.context['place_form'], PlaceForm)
        self.assertContains(response, 'Back to goals')

    def test_the_home_button_reads_add_goal_place_and_leads_to_the_page(self):
        response = self.client.get(reverse('home'))

        self.assertContains(response, 'Add goal/place')
        self.assertContains(response, f'href="{reverse("goal_place_create")}"')
        self.assertNotContains(response, 'Create a goal')

    def test_the_creation_page_asks_for_a_name_and_a_creation_time_only(self):
        response = self.client.get(reverse('goal_place_create'))

        self.assertContains(response, 'Creation date and time')
        self.assertContains(response, 'Times are Polish local time.')
        self.assertNotContains(response, 'starting amount')
        self.assertNotContains(response, 'Place for')

    def test_a_typed_creation_time_is_stored_on_the_goal(self):
        typed = fixture_now() - timedelta(days=2)

        self._post('Holiday', typed)

        self.assertEqual(Goal.objects.get(name='Holiday').created_at, typed)

    def test_a_blank_or_future_creation_time_is_refused_on_the_time_field(self):
        blank = self.client.post(reverse('goal_place_create'), {'name': 'Holiday'})
        future = self._post('Holiday', fixture_now() + timedelta(days=1))

        self.assertEqual(
            blank.context['goal_form'].errors['created_at'], ['Enter the date and time.'],
        )
        (message,) = future.context['goal_form'].errors['created_at']
        self.assertRegex(
            message,
            r'^The time cannot be in the future\. It is now \d{2}-\d{2}-\d{4} \d{2}:\d{2}\.$',
        )
        self.assertFalse(Goal.objects.filter(saver=self.saver).exists())

    def test_the_home_page_no_longer_accepts_goal_creation_posts(self):
        response = self.client.post(
            reverse('home'), {'name': 'Holiday', **time_fields(field='created_at')},
        )

        self.assertEqual(response.status_code, 405)
        self.assertFalse(Goal.objects.filter(saver=self.saver).exists())

    def test_a_name_that_races_past_the_pre_check_shows_the_duplicate_error(self):
        def concurrent_winner(saver, name, created_at, message=''):
            Goal.objects.create(saver=saver, name=name, created_at=FIXTURE_OPENED_AT)
            return create_goal(saver, name)

        with mock.patch('ledger.views.create_goal', side_effect=concurrent_winner):
            response = self._post('Holiday')

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'You already have a goal with this name.',
            response.context['goal_form'].errors['name'],
        )
        self.assertEqual(Goal.objects.filter(saver=self.saver).count(), 1)

    def test_an_unrelated_integrity_error_is_not_reported_as_a_duplicate(self):
        with mock.patch(
            'ledger.views.create_goal',
            side_effect=IntegrityError('CHECK constraint failed'),
        ):
            with self.assertRaises(IntegrityError):
                self._post('Holiday')

    def test_a_saver_field_in_the_post_is_ignored(self):
        other = User.objects.create_user(username='forged-other', password='unused')

        self.client.post(
            reverse('goal_place_create'),
            {'name': 'Holiday', 'saver': other.pk, **time_fields(field='created_at')},
        )

        self.assertEqual(Goal.objects.get(name='Holiday').saver, self.saver)
        self.assertFalse(Goal.objects.filter(saver=other).exists())

    def test_a_goal_name_containing_markup_is_rendered_escaped(self):
        self._post('<b>x</b>')

        response = self.client.get(reverse('home'))

        self.assertContains(response, '&lt;b&gt;x&lt;/b&gt;')
        self.assertNotContains(response, '<b>x</b>')

    def test_a_zero_balance_goal_shows_a_close_link_and_a_funded_goal_none(self):
        empty = create_goal(self.saver, 'Empty', 0)
        funded = create_goal(self.saver, 'Funded', 1250)

        response = self.client.get(reverse('home'))

        self.assertContains(response, f'href="{reverse("goal_close", args=[empty.pk])}"')
        self.assertNotContains(response, reverse('goal_close', args=[funded.pk]))

    def test_the_bottom_actions_follow_the_total_in_order(self):
        create_goal(self.saver, 'Holiday', 1250)

        content = self.client.get(reverse('home')).content.decode()

        positions = [
            content.index('Total: 12.50'),
            content.index(f'href="{reverse("goal_place_create")}"'),
            content.index(f'href="{reverse("places_lookup")}"'),
            content.index(f'href="{reverse("money_change")}"'),
            content.index(f'href="{reverse("password_change")}"'),
            content.index(f'action="{reverse("logout")}"'),
        ]
        self.assertEqual(positions, sorted(positions))

    def _money_change_state(self):
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'Record money change')
        return f'href="{reverse("money_change")}"' in response.content.decode(), response

    def test_record_money_change_is_disabled_without_goals(self):
        newcomer = User.objects.create_user(username='newcomer', password='unused')
        self.client.force_login(newcomer)

        enabled, response = self._money_change_state()

        self.assertFalse(enabled)
        self.assertFalse(response.context['can_record_money'])

    def test_record_money_change_is_disabled_with_goals_but_no_active_place(self):
        create_goal(self.saver, 'Holiday')
        retire_place(self.saver, self.bank.pk, fixture_now())

        enabled, response = self._money_change_state()

        self.assertFalse(enabled)
        self.assertFalse(response.context['can_record_money'])

    def test_record_money_change_is_disabled_with_an_active_place_but_no_goals(self):
        enabled, response = self._money_change_state()

        self.assertFalse(enabled)
        self.assertFalse(response.context['can_record_money'])

    def test_record_money_change_is_a_link_with_a_goal_and_an_active_place(self):
        create_goal(self.saver, 'Holiday')

        enabled, response = self._money_change_state()

        self.assertTrue(enabled)
        self.assertTrue(response.context['can_record_money'])

    def test_closing_the_last_goal_returns_the_saver_to_the_empty_state(self):
        goal = create_goal(self.saver, 'Empty', 0)

        self.client.post(reverse('goal_close', args=[goal.pk]), time_fields())

        response = self.client.get(reverse('home'))
        self.assertContains(response, 'You have no goals yet.')
        self.assertContains(response, 'Total: 0.00')
        self.assertIsNotNone(Goal.objects.get(pk=goal.pk).closed_at)

    def test_a_closed_goal_leaves_the_list_and_the_total_is_unchanged(self):
        create_goal(self.saver, 'Savings', 1250)
        closing = create_goal(self.saver, 'Trip', 0)

        self.client.post(reverse('goal_close', args=[closing.pk]), time_fields())

        response = self.client.get(reverse('home'))
        self.assertNotContains(response, 'Trip (closed on')
        self.assertNotContains(response, '<td>Trip</td>')
        self.assertContains(response, 'Total: 12.50')

    def test_each_active_place_gets_a_column_with_per_goal_balances(self):
        bank = self.bank
        cash = make_place(self.saver, 'Cash')
        holiday = create_goal(self.saver, 'Holiday', 1250, place=bank)
        goals.apply_movements(
            self.saver, {holiday.pk: goals.Movement(cash.pk, 300)}, {}, fixture_now(),
        )
        create_goal(self.saver, 'Car', 0)

        response = self.client.get(reverse('home'))

        self.assertContains(response, '<th>Bank</th>')
        self.assertContains(response, '<th>Cash</th>')
        rows = {row['name']: row for row in response.context['goal_rows']}
        self.assertEqual(rows['Holiday']['place_balances'], [Decimal('12.50'), Decimal('3.00')])
        self.assertEqual(rows['Holiday']['balance'], Decimal('15.50'))
        self.assertEqual(rows['Car']['place_balances'], [Decimal('0.00'), Decimal('0.00')])
        self.assertContains(response, 'Total: 15.50')

    def test_a_retired_place_has_no_column(self):
        bank = self.bank
        old = make_place(self.saver, 'Old card')
        create_goal(self.saver, 'Holiday', 1250, place=bank)
        retire_place(self.saver, old.pk, fixture_now())

        response = self.client.get(reverse('home'))

        self.assertContains(response, '<th>Bank</th>')
        self.assertNotContains(response, 'Old card')

import re
from datetime import UTC, datetime, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ledger.admin_identity import sync_admin_account
from ledger.forms import ENTRY_TIME_ZONE, DepositTimeField
from ledger.goals import goals_with_balances
from ledger.models import Place, Transaction
from ledger.tests.support import create_goal, fixture_now, make_place
from ledger.tests.test_admin_http import SAVER_INITIAL_PASSWORD as SAVER_PASSWORD
from ledger.tests.test_admin_http import SAVER_USERNAME
from ledger.tests.test_admin_identity import TEST_PASSWORD, TEST_USERNAME

User = get_user_model()


@override_settings(
    ADMIN_USERNAME=TEST_USERNAME,
    ADMIN_PASSWORD=TEST_PASSWORD,
    SECURE_SSL_REDIRECT=False,
)
class HomeMovementsTests(TestCase):
    def setUp(self):
        User.objects.all().delete()
        sync_admin_account('default')
        self.saver = User.objects.create_user(username=SAVER_USERNAME, password=SAVER_PASSWORD)
        self.client.force_login(self.saver)
        self.bank = make_place(self.saver, 'Bank')
        self.holiday = create_goal(self.saver, 'Holiday', 1250, place=self.bank)
        self.car = create_goal(self.saver, 'Car', 300, place=self.bank)

    def _balances(self, saver=None):
        return {
            goal.name: goal.balance_minor
            for goal in goals_with_balances(saver or self.saver)
        }

    def _row(self, goal, action, amount=''):
        return {
            f'action_{goal.pk}': action,
            f'amount_{goal.pk}': amount,
            f'place_{goal.pk}': self.bank.pk,
        }

    def _apply(self, **fields):
        if 'occurred_at_0' not in fields:
            fields.update(self._time(fixture_now()))
        return self.client.post(reverse('movements'), fields)

    def _time(self, moment):
        local = moment.astimezone(ENTRY_TIME_ZONE)
        return {
            'occurred_at_0': local.day,
            'occurred_at_1': local.month,
            'occurred_at_2': local.year,
            'occurred_at_3': local.hour,
            'occurred_at_4': local.minute,
        }

    def test_a_valid_batch_redirects_to_the_money_page_and_updates_both_balances(self):
        fields = {
            **self._row(self.holiday, 'deposit', '5.00'),
            **self._row(self.car, 'withdrawal', '1.00'),
        }

        response = self._apply(**fields)

        self.assertRedirects(response, reverse('money_change'), fetch_redirect_response=False)
        self.assertEqual(self._balances(), {'Holiday': 1750, 'Car': 200})
        self.assertContains(self.client.get(reverse('money_change')), 'Money change recorded.')
        home = self.client.get(reverse('home'))
        self.assertContains(home, '<td>17.50</td>')
        self.assertContains(home, '<td>2.00</td>')
        self.assertContains(home, 'Total: 19.50')

    def test_a_goal_set_to_dash_is_not_written_even_with_an_amount(self):
        fields = {
            **self._row(self.holiday, 'none', '9.00'),
            **self._row(self.car, 'deposit', '1.00'),
        }

        response = self._apply(**fields)

        self.assertRedirects(response, reverse('money_change'), fetch_redirect_response=False)
        self.assertEqual(self._balances(), {'Holiday': 1250, 'Car': 400})
        self.assertEqual(Transaction.objects.count(), 3)

    def test_an_invalid_row_returns_200_names_the_field_and_writes_nothing(self):
        fields = {
            **self._row(self.holiday, 'deposit', '1.00'),
            **self._row(self.car, 'withdrawal', '5.00'),
        }

        response = self._apply(**fields)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'ledger/money.html')
        errors = response.context['movements_form'].errors
        self.assertEqual(
            errors[f'amount_{self.car.pk}'],
            ["Withdrawal exceeds the goal's balance in Bank."],
        )
        self.assertNotIn(f'amount_{self.holiday.pk}', errors)
        self.assertContains(response, "Withdrawal exceeds the goal&#x27;s balance in Bank.")
        self.assertEqual(self._balances(), {'Holiday': 1250, 'Car': 300})
        self.assertEqual(Transaction.objects.count(), 2)

    def test_the_selected_action_is_kept_when_the_batch_is_rejected(self):
        fields = {
            **self._row(self.car, 'withdrawal', '5.00'),
        }

        response = self._apply(**fields)

        self.assertContains(
            response, '<option value="withdrawal" selected>Withdraw</option>', count=1,
        )

    def test_an_action_without_an_amount_is_rejected_and_writes_nothing(self):
        response = self._apply(**self._row(self.holiday, 'deposit'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['movements_form'].errors[f'amount_{self.holiday.pk}'],
            ['Enter an amount.'],
        )
        self.assertEqual(Transaction.objects.count(), 2)

    def test_an_amount_below_one_cent_is_rejected_and_writes_nothing(self):
        response = self._apply(**self._row(self.holiday, 'deposit', '0'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['movements_form'].errors[f'amount_{self.holiday.pk}'],
            ['Amount must be at least 0.01.'],
        )
        self.assertEqual(Transaction.objects.count(), 2)

    def test_an_unknown_action_is_rejected_and_writes_nothing(self):
        response = self._apply(**self._row(self.holiday, 'transfer', '1.00'))

        self.assertEqual(response.status_code, 200)
        self.assertIn(f'action_{self.holiday.pk}', response.context['movements_form'].errors)
        self.assertEqual(Transaction.objects.count(), 2)

    def test_all_dashes_is_rejected_and_writes_nothing(self):
        response = self._apply(
            **self._row(self.holiday, 'none'),
            **self._row(self.car, 'none'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'First pick Deposit/Withdraw option and enter a positive amount.',
            response.context['movements_form'].non_field_errors(),
        )
        self.assertEqual(Transaction.objects.count(), 2)

    def test_a_goal_id_not_owned_by_the_saver_is_ignored(self):
        other = User.objects.create_user(username='forged-other', password='unused')
        their_goal = create_goal(other, 'Their goal', 1000)

        response = self._apply(
            **self._row(self.holiday, 'deposit', '2.00'),
            **self._row(self.car, 'none'),
            **self._row(their_goal, 'deposit', '9.00'),
        )

        self.assertRedirects(response, reverse('money_change'), fetch_redirect_response=False)
        self.assertEqual(self._balances(), {'Holiday': 1450, 'Car': 300})
        self.assertEqual(self._balances(other), {'Their goal': 1000})

    def test_a_forged_goal_id_alone_writes_nothing(self):
        other = User.objects.create_user(username='forged-only', password='unused')
        their_goal = create_goal(other, 'Their goal', 1000)

        response = self._apply(
            **self._row(self.holiday, 'none'),
            **self._row(self.car, 'none'),
            **self._row(their_goal, 'deposit', '9.00'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'First pick Deposit/Withdraw option and enter a positive amount.',
            response.context['movements_form'].non_field_errors(),
        )
        self.assertEqual(self._balances(other), {'Their goal': 1000})

    def test_the_matrix_lists_only_the_savers_goals(self):
        other = User.objects.create_user(username='other-saver', password='unused')
        create_goal(other, 'Someone else', 100)

        response = self.client.get(reverse('money_change'))

        self.assertContains(response, f'name="action_{self.holiday.pk}"')
        self.assertContains(response, f'name="action_{self.car.pk}"')
        self.assertNotContains(response, 'Someone else')

    def test_the_matrix_has_the_goal_balance_action_and_amount_columns(self):
        response = self.client.get(reverse('money_change'))

        thead = re.search(r'<thead>(.*?)</thead>', response.content.decode(), re.DOTALL)
        self.assertIsNotNone(thead)
        labels = re.findall(r'<th[^>]*>([^<]*)</th>', thead.group(1))
        self.assertEqual(labels, ['Goal', 'Balance', 'Deposit/Withdraw', 'Place', 'Amount'])

    def test_the_matrix_uses_a_fixed_column_layout(self):
        # Error text in a cell must not resize the columns and move the header.
        response = self._apply(
            **self._row(self.holiday, 'none'),
            **self._row(self.car, 'withdrawal', '999.00'),
        )
        self.assertContains(response, "Withdrawal exceeds the goal&#x27;s balance in Bank.")

    def test_each_row_defaults_to_dash_with_the_amount_disabled(self):
        response = self.client.get(reverse('money_change'))

        self.assertContains(
            response, '<option value="none" selected>-</option>', count=2,
        )
        for goal in (self.holiday, self.car):
            self.assertRegex(
                response.content.decode(),
                rf'name="amount_{goal.pk}"[^>]*\sdisabled',
            )

    def test_only_the_row_with_an_action_has_its_amount_enabled(self):
        response = self._apply(
            **self._row(self.holiday, 'deposit', 'abc'),
            **self._row(self.car, 'none'),
        )

        page = response.content.decode()
        self.assertNotRegex(page, rf'name="amount_{self.holiday.pk}"[^>]*\sdisabled')
        self.assertRegex(page, rf'name="amount_{self.car.pk}"[^>]*\sdisabled')

    def test_with_no_goals_the_money_page_redirects_home_with_a_notice(self):
        newcomer = User.objects.create_user(username='newcomer', password='unused')
        self.client.force_login(newcomer)

        response = self.client.get(reverse('money_change'))

        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)
        self.assertContains(
            self.client.get(reverse('home')),
            'Create a goal before recording money changes.',
        )

    def test_with_no_goals_a_batch_redirects_home_with_the_notice_and_writes_nothing(self):
        self.client.force_login(User.objects.create_user(username='newcomer', password='unused'))

        response = self._apply(**self._row(self.holiday, 'deposit', '1.00'))

        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)
        self.assertEqual(Transaction.objects.count(), 2)

    def test_the_money_page_has_the_deposit_and_interest_cards_and_a_back_link(self):
        response = self.client.get(reverse('money_change'))

        self.assertContains(response, 'Record money change')
        self.assertContains(response, 'Deposit or withdraw')
        self.assertContains(response, 'Add interest or fee')
        self.assertContains(response, 'Back to goals')

    def test_the_apply_button_carries_the_double_submit_handler(self):
        response = self.client.get(reverse('money_change'))

        self.assertContains(
            response,
            f'action="{reverse("movements")}" '
            "onsubmit=\"this.querySelector('button[type=submit]').disabled = true;\"",
        )
        content = response.content.decode()
        start = content.index(f'action="{reverse("movements")}"')
        movements_form = content[start:content.index('</form>', start)]
        self.assertEqual(movements_form.count('>Apply</button>'), 1)

    def test_the_movements_route_rejects_get(self):
        response = self.client.get(reverse('movements'))

        self.assertEqual(response.status_code, 405)

    def test_a_row_with_an_action_and_no_place_is_rejected_and_writes_nothing(self):
        response = self._apply(**{
            f'action_{self.holiday.pk}': 'deposit',
            f'amount_{self.holiday.pk}': '1.00',
            f'place_{self.holiday.pk}': '',
            **self._row(self.car, 'none'),
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['movements_form'].errors[f'place_{self.holiday.pk}'],
            ['Choose a place.'],
        )
        self.assertEqual(Transaction.objects.count(), 2)

    def test_a_deposit_time_in_the_future_is_refused_on_the_time_field(self):
        future = timezone.now() + timedelta(hours=1)

        response = self._apply(
            **self._row(self.holiday, 'deposit', '1.00'),
            **self._row(self.car, 'none'),
            **self._time(future),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['movements_form'].errors['occurred_at'],
            ['The time cannot be in the future.'],
        )
        self.assertEqual(Transaction.objects.count(), 2)

    def test_the_money_page_offers_the_places_and_the_deposit_time(self):
        response = self.client.get(reverse('money_change'))

        self.assertContains(response, '>Bank</option>')
        self.assertContains(response, 'Deposit/withdraw date and time')
        self.assertContains(response, 'Times are Polish local time.')
        self.assertNotContains(response, 'blank')

    def test_no_place_select_offers_an_empty_choice_and_the_first_place_is_preselected(self):
        make_place(self.saver, 'Cash')

        response = self.client.get(reverse('money_change'))

        self.assertNotContains(response, '---------')
        first_place = response.context['movement_rows'][0]['place']
        self.assertEqual([value for value, _ in first_place.field.choices], [
            place.pk for place in Place.objects.filter(saver=self.saver)
        ])
        self.assertEqual(first_place.value(), self.bank.pk)
        self.assertEqual(response.context['entry_form']['place'].value(), self.bank.pk)

    def test_the_time_fields_have_no_prefilled_value(self):
        response = self.client.get(reverse('money_change'))

        for form in (response.context['movements_form'], response.context['entry_form']):
            self.assertNotIn('value=', str(form['occurred_at']))

    def test_with_no_active_place_the_money_page_redirects_to_the_add_page_with_a_notice(self):
        newcomer = User.objects.create_user(username='no-place-saver', password='unused')
        create_goal(newcomer, 'Empty', 0)
        self.client.force_login(newcomer)

        response = self.client.get(reverse('money_change'))

        self.assertRedirects(
            response, reverse('goal_place_create'), fetch_redirect_response=False,
        )
        self.assertContains(
            self.client.get(reverse('goal_place_create')),
            'Add an active place before recording money changes.',
        )

    def test_a_blank_time_is_refused_on_the_time_field_and_writes_nothing(self):
        response = self.client.post(
            reverse('movements'),
            {**self._row(self.holiday, 'deposit', '1.00'), **self._row(self.car, 'none')},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['movements_form'].errors['occurred_at'],
            ['Enter the date and time.'],
        )
        self.assertEqual(Transaction.objects.count(), 2)

    def test_a_partly_filled_time_is_refused_with_the_incomplete_message(self):
        response = self._apply(
            **self._row(self.holiday, 'deposit', '1.00'),
            **self._row(self.car, 'none'),
            occurred_at_0=1,
        )

        self.assertEqual(
            response.context['movements_form'].errors['occurred_at'],
            ['Enter the full date and time.'],
        )
        self.assertEqual(Transaction.objects.count(), 2)

    def test_a_deposit_time_is_read_as_polish_time_and_stored_as_utc(self):
        Transaction.objects.update(occurred_at=datetime(2019, 1, 1, tzinfo=UTC))

        response = self._apply(
            **self._row(self.holiday, 'deposit', '1.00'),
            **self._row(self.car, 'none'),
            **self._time(datetime(2020, 1, 1, 10, 30, tzinfo=ENTRY_TIME_ZONE)),
        )

        self.assertRedirects(response, reverse('money_change'), fetch_redirect_response=False)
        deposit = Transaction.objects.get(goal=self.holiday, amount_minor=100)
        self.assertEqual(deposit.occurred_at, datetime(2020, 1, 1, 9, 30, tzinfo=UTC))

    def test_polish_summer_time_is_two_hours_ahead_of_utc(self):
        field = DepositTimeField()

        winter = field.clean([1, 1, 2020, 10, 30])
        summer = field.clean([1, 7, 2020, 10, 30])

        self.assertEqual(winter, datetime(2020, 1, 1, 9, 30, tzinfo=UTC))
        self.assertEqual(summer, datetime(2020, 7, 1, 8, 30, tzinfo=UTC))

    def test_an_impossible_or_partial_deposit_time_is_refused_and_writes_nothing(self):
        cases = {
            'the 31st of February': {
                'occurred_at_0': 31, 'occurred_at_1': 2, 'occurred_at_2': 2020,
                'occurred_at_3': 10, 'occurred_at_4': 30,
            },
            'hour 24': {
                'occurred_at_0': 1, 'occurred_at_1': 1, 'occurred_at_2': 2020,
                'occurred_at_3': 24, 'occurred_at_4': 0,
            },
            'only the day': {'occurred_at_0': 1},
        }
        for label, time_fields in cases.items():
            with self.subTest(case=label):
                response = self._apply(
                    **self._row(self.holiday, 'deposit', '1.00'),
                    **self._row(self.car, 'none'),
                    **time_fields,
                )

                self.assertEqual(response.status_code, 200)
                self.assertIn('occurred_at', response.context['movements_form'].errors)
        self.assertEqual(Transaction.objects.count(), 2)

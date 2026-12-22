import json
import re
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ledger.admin_identity import sync_admin_account
from ledger.forms import ENTRY_TIME_ZONE, DepositTimeField
from ledger.goals import close_goal, goals_with_balances
from ledger.models import Place, Transaction
from ledger.places import retire_place
from ledger.tests.support import create_goal, fixture_now, make_entry, make_place
from ledger.tests.test_admin_http import SAVER_INITIAL_PASSWORD as SAVER_PASSWORD
from ledger.tests.test_admin_http import SAVER_USERNAME
from ledger.tests.test_admin_identity import TEST_PASSWORD, TEST_USERNAME

User = get_user_model()


class _JsonScriptReader(HTMLParser):
    """Collects the text of the `<script>` element with the given id."""

    def __init__(self, script_id):
        super().__init__()
        self.script_id = script_id
        self.text = None
        self._inside = False

    def handle_starttag(self, tag, attrs):
        if tag == 'script' and dict(attrs).get('id') == self.script_id:
            self._inside = True
            self.text = ''

    def handle_endtag(self, tag):
        if tag == 'script':
            self._inside = False

    def handle_data(self, data):
        if self._inside:
            self.text += data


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

    def _fields(self, goal, action, amount='', place=None):
        return {
            'goal': goal.pk,
            'action': action,
            'amount': amount,
            'place': (place or self.bank).pk,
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

    def test_a_valid_deposit_redirects_to_the_money_page_and_updates_the_balance(self):
        response = self._apply(**self._fields(self.holiday, 'deposit', '5.00'))

        self.assertRedirects(response, reverse('money_change'), fetch_redirect_response=False)
        self.assertEqual(self._balances(), {'Holiday': 1750, 'Car': 300})
        self.assertContains(self.client.get(reverse('money_change')), 'Money change recorded.')
        home = self.client.get(reverse('home'))
        self.assertContains(home, '<td>17.50</td>')
        self.assertContains(home, '<td>3.00</td>')
        self.assertContains(home, 'Total: 20.50')

    def test_a_valid_withdrawal_lowers_only_the_chosen_goal(self):
        response = self._apply(**self._fields(self.car, 'withdrawal', '1.00'))

        self.assertRedirects(response, reverse('money_change'), fetch_redirect_response=False)
        self.assertEqual(self._balances(), {'Holiday': 1250, 'Car': 200})
        self.assertEqual(Transaction.objects.count(), 3)

    def test_a_withdrawal_over_the_balance_returns_200_names_the_amount_and_writes_nothing(self):
        response = self._apply(**self._fields(self.car, 'withdrawal', '5.00'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'ledger/money.html')
        self.assertEqual(
            response.context['movements_form'].errors['amount'],
            ["Withdrawal exceeds the goal's balance in Bank."],
        )
        self.assertContains(response, "Withdrawal exceeds the goal&#x27;s balance in Bank.")
        self.assertEqual(self._balances(), {'Holiday': 1250, 'Car': 300})
        self.assertEqual(Transaction.objects.count(), 2)

    def test_the_chosen_goal_and_action_are_kept_when_the_change_is_rejected(self):
        response = self._apply(**self._fields(self.car, 'withdrawal', '5.00'))

        self.assertContains(
            response, '<option value="withdrawal" selected>Withdraw</option>', count=1,
        )
        self.assertContains(response, f'<option value="{self.car.pk}" selected>', count=1)

    def test_an_amount_is_required(self):
        response = self._apply(**self._fields(self.holiday, 'deposit'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['movements_form'].errors['amount'], ['Enter an amount.'],
        )
        self.assertEqual(Transaction.objects.count(), 2)

    def test_an_amount_below_one_cent_is_rejected_and_writes_nothing(self):
        response = self._apply(**self._fields(self.holiday, 'deposit', '0'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['movements_form'].errors['amount'],
            ['Amount must be at least 0.01.'],
        )
        self.assertEqual(Transaction.objects.count(), 2)

    def test_an_unknown_action_is_rejected_and_writes_nothing(self):
        for action in ('transfer', 'none', ''):
            with self.subTest(action=action):
                response = self._apply(**self._fields(self.holiday, action, '1.00'))

                self.assertEqual(response.status_code, 200)
                self.assertIn('action', response.context['movements_form'].errors)
        self.assertEqual(Transaction.objects.count(), 2)

    def test_no_goal_chosen_is_rejected_and_writes_nothing(self):
        fields = self._fields(self.holiday, 'deposit', '1.00')
        fields['goal'] = ''

        response = self._apply(**fields)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['movements_form'].errors['goal'], ['Choose a goal.'])
        self.assertEqual(Transaction.objects.count(), 2)

    def test_a_goal_id_not_owned_by_the_saver_is_refused_and_writes_nothing(self):
        other = User.objects.create_user(username='forged-other', password='unused')
        their_goal = create_goal(other, 'Their goal', 1000)

        response = self._apply(**self._fields(their_goal, 'deposit', '9.00'))

        self.assertEqual(response.status_code, 200)
        self.assertIn('goal', response.context['movements_form'].errors)
        self.assertEqual(self._balances(), {'Holiday': 1250, 'Car': 300})
        self.assertEqual(self._balances(other), {'Their goal': 1000})

    def test_the_goal_dropdown_lists_only_the_savers_goals_with_their_balances(self):
        other = User.objects.create_user(username='other-saver', password='unused')
        create_goal(other, 'Someone else', 100)

        response = self.client.get(reverse('money_change'))

        goal_field = response.context['movements_form']['goal']
        self.assertEqual(
            [label for _, label in goal_field.field.choices],
            ['Holiday (balance 12.50)', 'Car (balance 3.00)'],
        )
        self.assertEqual(goal_field.value(), self.holiday.pk)
        self.assertNotContains(response, 'Someone else')

    def test_the_form_is_one_row_with_goal_action_place_and_amount_columns(self):
        response = self.client.get(reverse('money_change'))

        content = response.content.decode()
        start = content.index(f'action="{reverse("movements")}"')
        movements = content[start:content.index('</form>', start)]
        thead = re.search(r'<thead>(.*?)</thead>', movements, re.DOTALL)
        self.assertIsNotNone(thead)
        labels = re.findall(r'<th[^>]*>([^<]*)</th>', thead.group(1))
        self.assertEqual(labels, ['Goal', 'Deposit/Withdraw', 'Place', 'Amount'])
        self.assertEqual(movements.count('<tr'), 2)

    def test_the_action_offers_deposit_and_withdraw_only_and_defaults_to_deposit(self):
        response = self.client.get(reverse('money_change'))

        action = response.context['movements_form']['action']
        self.assertEqual(
            [label for _, label in action.field.choices], ['Deposit', 'Withdraw'],
        )
        self.assertEqual(action.value(), 'deposit')
        self.assertNotContains(response, 'value="none"')
        self.assertNotRegex(response.content.decode(), r'name="amount"[^>]*\sdisabled')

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

        response = self._apply(**self._fields(self.holiday, 'deposit', '1.00'))

        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)
        self.assertEqual(Transaction.objects.count(), 2)

    def test_the_money_page_has_the_deposit_and_interest_cards_and_a_back_link(self):
        response = self.client.get(reverse('money_change'))

        self.assertContains(response, 'Record money change')
        self.assertContains(response, 'Deposit or withdraw')
        self.assertContains(response, 'Add interest or fee')
        self.assertContains(response, 'Back to goals')

    def test_the_money_forms_have_no_inline_submit_handler_and_load_forms_js(self):
        response = self.client.get(reverse('money_change'))

        self.assertNotContains(response, 'onsubmit')
        # Static URLs carry a content hash in tests (forms.<hash>.js).
        self.assertRegex(response.content.decode(), r'ledger/forms\.(?:\w+\.)?js')
        content = response.content.decode()
        start = content.index(f'action="{reverse("movements")}"')
        movements_form = content[start:content.index('</form>', start)]
        self.assertEqual(movements_form.count('>Apply</button>'), 1)

    def _embedded_limits(self, response):
        parser = _JsonScriptReader('money-limits')
        parser.feed(response.content.decode())
        self.assertIsNotNone(parser.text)
        return json.loads(parser.text)

    def test_the_money_page_embeds_the_limits_as_decimal_strings(self):
        cash = make_place(self.saver, 'Cash')
        make_entry(
            goal=self.holiday, place=cash, kind=Transaction.Kind.DEPOSIT, amount_minor=50050,
        )

        limits = self._embedded_limits(self.client.get(reverse('money_change')))

        self.assertEqual(limits, {
            'goalPlace': {
                str(self.holiday.pk): {str(self.bank.pk): '12.50', str(cash.pk): '500.50'},
                str(self.car.pk): {str(self.bank.pk): '3.00'},
            },
            'place': {str(self.bank.pk): '15.50', str(cash.pk): '500.50'},
        })

    def test_the_limits_leave_out_other_savers_retired_places_and_closed_goals(self):
        other = User.objects.create_user(username='limits-other', password='unused')
        other_place = make_place(other, 'Their bank')
        other_goal = create_goal(other, 'Theirs', 7700, place=other_place)
        retired = make_place(self.saver, 'Old card')
        retire_place(self.saver, retired.pk, fixture_now())
        done = create_goal(self.saver, 'Done', 0)
        close_goal(self.saver, done.pk, occurred_at=fixture_now())

        limits = self._embedded_limits(self.client.get(reverse('money_change')))

        self.assertEqual(set(limits['goalPlace']), {str(self.holiday.pk), str(self.car.pk)})
        self.assertEqual(set(limits['place']), {str(self.bank.pk)})
        self.assertNotIn(str(other_goal.pk), limits['goalPlace'])
        self.assertNotIn(str(other_place.pk), limits['place'])
        self.assertNotIn('77.00', json.dumps(limits))

    def test_the_limits_are_embedded_again_when_a_form_error_re_renders_the_page(self):
        fields = self._fields(self.holiday, 'withdrawal', '999.00')

        response = self._apply(**fields)

        self.assertEqual(response.status_code, 200)
        limits = self._embedded_limits(response)
        self.assertEqual(
            limits['goalPlace'][str(self.holiday.pk)], {str(self.bank.pk): '12.50'},
        )

    def test_the_amount_cells_carry_a_hidden_hint_and_the_forms_are_marked(self):
        content = self.client.get(reverse('money_change')).content.decode()

        self.assertIn('data-limit-form="movements"', content)
        self.assertIn('data-limit-form="entry"', content)
        self.assertEqual(content.count('data-limit-hint'), 2)

    def test_the_movements_route_rejects_get(self):
        response = self.client.get(reverse('movements'))

        self.assertEqual(response.status_code, 405)

    def test_a_change_with_no_place_is_rejected_and_writes_nothing(self):
        fields = self._fields(self.holiday, 'deposit', '1.00')
        fields['place'] = ''

        response = self._apply(**fields)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['movements_form'].errors['place'],
            ['Choose a place.'],
        )
        self.assertEqual(Transaction.objects.count(), 2)

    def test_a_deposit_time_in_the_future_is_refused_on_the_time_field(self):
        future = timezone.now() + timedelta(hours=1)

        response = self._apply(
            **self._fields(self.holiday, 'deposit', '1.00'),
            **self._time(future),
        )

        self.assertEqual(response.status_code, 200)
        (message,) = response.context['movements_form'].errors['occurred_at']
        self.assertRegex(
            message,
            r'^The time cannot be in the future\. It is now \d{2}-\d{2}-\d{4} \d{2}:\d{2}\.$',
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
        first_place = response.context['movements_form']['place']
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
            self._fields(self.holiday, 'deposit', '1.00'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['movements_form'].errors['occurred_at'],
            ['Enter the date and time.'],
        )
        self.assertEqual(Transaction.objects.count(), 2)

    def test_a_partly_filled_time_is_refused_with_the_incomplete_message(self):
        response = self._apply(
            **self._fields(self.holiday, 'deposit', '1.00'),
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
            **self._fields(self.holiday, 'deposit', '1.00'),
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
                    **self._fields(self.holiday, 'deposit', '1.00'),
                    **time_fields,
                )

                self.assertEqual(response.status_code, 200)
                self.assertIn('occurred_at', response.context['movements_form'].errors)
        self.assertEqual(Transaction.objects.count(), 2)

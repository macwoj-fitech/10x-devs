from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ledger.admin_identity import sync_admin_account
from ledger.forms import EntryForm
from ledger.goals import format_local_time, goals_with_balances
from ledger.models import Transaction
from ledger.tests.support import create_goal, default_place, make_place, time_fields
from ledger.tests.test_admin_http import SAVER_INITIAL_PASSWORD as SAVER_PASSWORD
from ledger.tests.test_admin_http import SAVER_USERNAME
from ledger.tests.test_admin_identity import TEST_PASSWORD, TEST_USERNAME

User = get_user_model()


class InterestFormTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='form-saver', password='unused')
        self.bank = make_place(self.saver, 'Bank')

    def form_for(self, amount):
        return EntryForm(
            {'entry_type': 'interest', 'amount': amount, 'place': self.bank.pk, **time_fields()},
            places=[self.bank],
        )

    def test_an_entry_without_a_place_is_rejected(self):
        form = EntryForm(
            {'entry_type': 'interest', 'amount': '5', **time_fields()}, places=[self.bank],
        )

        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors['place'], ['Choose a place.'])

    def test_the_place_select_has_no_empty_choice_and_preselects_the_first_place(self):
        other = make_place(self.saver, 'Cash')
        form = EntryForm(places=[self.bank, other])

        self.assertEqual([value for value, _ in form.fields['place'].choices], [
            self.bank.pk, other.pk,
        ])
        self.assertEqual(form['place'].value(), self.bank.pk)
        self.assertIsNone(EntryForm(places=[])['place'].value())

    def test_zero_negative_and_over_two_decimals_are_rejected(self):
        for amount in ('0', '0.00', '-1.00', '1.001'):
            with self.subTest(amount=amount):
                self.assertFalse(self.form_for(amount).is_valid())

    def test_a_blank_time_is_rejected(self):
        form = EntryForm(
            {'entry_type': 'interest', 'amount': '5', 'place': self.bank.pk}, places=[self.bank],
        )

        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors['occurred_at'], ['Enter the date and time.'])

    def test_a_partly_filled_time_is_rejected_as_incomplete(self):
        form = EntryForm(
            {
                'entry_type': 'interest', 'amount': '5', 'place': self.bank.pk,
                'occurred_at_0': 1,
            },
            places=[self.bank],
        )

        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors['occurred_at'], ['Enter the full date and time.'])

    def test_a_valid_amount_converts_to_minor_units(self):
        form = self.form_for('12.34')

        self.assertTrue(form.is_valid())
        self.assertEqual(form.amount_minor(), 1234)

    def test_a_whole_amount_converts_to_minor_units(self):
        form = self.form_for('5')

        self.assertTrue(form.is_valid())
        self.assertEqual(form.amount_minor(), 500)


@override_settings(
    ADMIN_USERNAME=TEST_USERNAME,
    ADMIN_PASSWORD=TEST_PASSWORD,
    SECURE_SSL_REDIRECT=False,
)
class HomeInterestTests(TestCase):
    def setUp(self):
        User.objects.all().delete()
        sync_admin_account('default')
        self.saver = User.objects.create_user(username=SAVER_USERNAME, password=SAVER_PASSWORD)
        self.client.force_login(self.saver)

    def _post(self, amount):
        return self.client.post(reverse('entries'), {
            'entry_type': 'interest', 'amount': amount, 'place': default_place(self.saver).pk,
            **time_fields(),
        })

    def interest_rows(self):
        return Transaction.objects.filter(kind=Transaction.Kind.INTEREST)

    def test_a_valid_post_redirects_to_the_money_page_and_the_home_page_shows_the_new_balance(self):
        create_goal(self.saver, 'Holiday', 1000)

        response = self._post('0.50')

        self.assertRedirects(response, reverse('money_change'), fetch_redirect_response=False)
        self.assertEqual(sum(self.interest_rows().values_list('amount_minor', flat=True)), 50)
        self.assertContains(self.client.get(reverse('money_change')), 'Money change recorded.')
        home = self.client.get(reverse('home'))
        self.assertContains(home, 'Total: 10.50')

    def test_interest_raises_every_goal_and_the_increases_sum_to_the_amount(self):
        create_goal(self.saver, 'First', 1000)
        create_goal(self.saver, 'Second', 2000)

        self._post('1.00')

        balances = {goal.name: goal.balance_minor for goal in goals_with_balances(self.saver)}
        self.assertEqual(balances['First'] + balances['Second'], 3000 + 100)
        self.assertEqual(sum(self.interest_rows().values_list('amount_minor', flat=True)), 100)

    def test_a_post_rejected_because_all_balances_are_zero_rerenders_with_error(self):
        make_place(self.saver, 'Bank')
        create_goal(self.saver, 'Empty', 0)

        response = self._post('5.00')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Add interest')
        self.assertFalse(self.interest_rows().exists())

    def test_a_post_with_no_goals_redirects_home_with_the_notice_and_writes_nothing(self):
        response = self._post('5.00')

        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)
        self.assertContains(
            self.client.get(reverse('home')),
            'Create a goal before recording money changes.',
        )
        self.assertFalse(self.interest_rows().exists())

    def test_an_invalid_amount_rerenders_and_writes_nothing(self):
        create_goal(self.saver, 'Holiday', 1000)

        response = self._post('0')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.interest_rows().exists())

    def test_a_blank_time_is_refused_on_the_time_field_and_writes_nothing(self):
        create_goal(self.saver, 'Holiday', 1000)

        response = self.client.post(reverse('entries'), {
            'entry_type': 'interest', 'amount': '0.50', 'place': default_place(self.saver).pk,
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['entry_form'].errors['occurred_at'], ['Enter the date and time.'],
        )
        self.assertFalse(self.interest_rows().exists())

    def test_an_interest_time_before_the_latest_transaction_is_refused_on_the_time_field(self):
        create_goal(self.saver, 'Holiday', 1000)
        earlier = timezone.now() - timedelta(days=40)

        response = self.client.post(reverse('entries'), {
            'entry_type': 'interest',
            'amount': '0.50',
            'place': default_place(self.saver).pk,
            **time_fields(earlier),
        })

        self.assertEqual(response.status_code, 200)
        latest = Transaction.objects.order_by('-occurred_at').first().occurred_at
        self.assertEqual(
            response.context['entry_form'].errors['occurred_at'],
            [
                f'Enter a time after {format_local_time(latest)}: '
                'the latest entry in Default place is then.',
            ],
        )
        self.assertFalse(self.interest_rows().exists())

    def test_anonymous_post_is_refused_and_writes_nothing(self):
        create_goal(self.saver, 'Holiday', 1000)
        self.client.logout()

        response = self._post('5.00')

        login_redirect = f'{reverse("login")}?next={reverse("entries")}'
        self.assertRedirects(response, login_redirect, fetch_redirect_response=False)
        self.assertFalse(self.interest_rows().exists())

    def test_the_money_page_renders_the_interest_form_after_the_matrix(self):
        create_goal(self.saver, 'Holiday', 1000)

        response = self.client.get(reverse('money_change'))

        content = response.content.decode()
        matrix = content.index(f'action="{reverse("movements")}"')
        interest = content.index(f'action="{reverse("entries")}"')
        self.assertLess(matrix, interest)

    def test_the_interest_fee_form_lists_interest_fee_place_and_amount_in_order(self):
        create_goal(self.saver, 'Holiday', 1000)

        response = self.client.get(reverse('money_change'))

        content = response.content.decode()
        entry_form = content[content.index(f'action="{reverse("entries")}"'):]
        positions = [
            entry_form.index(f'<th>{label}</th>') for label in ('Interest/Fee', 'Place', 'Amount')
        ]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(
            list(response.context['entry_form'].fields),
            ['entry_type', 'place', 'amount', 'occurred_at', 'message'],
        )
        self.assertEqual(response.context['entry_form']['entry_type'].value(), 'interest')
        self.assertLess(entry_form.index('<th>Amount</th>'), entry_form.index('date and time'))

    def test_the_interest_form_has_no_inline_submit_handler_and_loads_forms_js(self):
        create_goal(self.saver, 'Holiday', 1000)

        response = self.client.get(reverse('money_change'))

        self.assertNotContains(response, 'onsubmit')
        # Static URLs carry a content hash in tests (forms.<hash>.js).
        self.assertRegex(response.content.decode(), r'ledger/forms\.(?:\w+\.)?js')
        content = response.content.decode()
        start = content.index(f'action="{reverse("entries")}"')
        interest_form = content[start:content.index('</form>', start)]
        self.assertEqual(interest_form.count('>Apply</button>'), 1)

    def test_a_savers_interest_never_changes_another_savers_goals(self):
        other = User.objects.create_user(username='other-saver', password='unused')
        create_goal(other, 'Theirs', 5000)
        create_goal(self.saver, 'Mine', 1000)

        self._post('2.00')

        self.assertFalse(self.interest_rows().filter(goal__saver=other).exists())
        other_balances = [goal.balance_minor for goal in goals_with_balances(other)]
        self.assertEqual(other_balances, [5000])

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from ledger.admin_identity import sync_admin_account
from ledger.models import Transaction
from ledger.tests.support import create_goal, default_place, time_fields
from ledger.tests.test_admin_http import SAVER_INITIAL_PASSWORD as SAVER_PASSWORD
from ledger.tests.test_admin_http import SAVER_USERNAME
from ledger.tests.test_admin_identity import TEST_PASSWORD, TEST_USERNAME

User = get_user_model()


@override_settings(
    ADMIN_USERNAME=TEST_USERNAME,
    ADMIN_PASSWORD=TEST_PASSWORD,
    SECURE_SSL_REDIRECT=False,
)
class HomeFeeTests(TestCase):
    def setUp(self):
        User.objects.all().delete()
        sync_admin_account('default')
        self.saver = User.objects.create_user(username=SAVER_USERNAME, password=SAVER_PASSWORD)
        self.client.force_login(self.saver)

    def _post(self, entry_type, amount):
        return self.client.post(
            reverse('entries'),
            {
                'entry_type': entry_type, 'amount': amount, 'place': default_place(self.saver).pk,
                **time_fields(),
            },
        )

    def fee_rows(self):
        return Transaction.objects.filter(kind=Transaction.Kind.FEE)

    def interest_rows(self):
        return Transaction.objects.filter(kind=Transaction.Kind.INTEREST)

    def test_the_money_page_has_one_entry_form_posting_to_the_entries_url(self):
        create_goal(self.saver, 'Holiday', 1000)

        money = self.client.get(reverse('money_change'))

        self.assertContains(money, 'Add interest or fee')
        self.assertContains(money, f'action="{reverse("entries")}"')

    def test_the_entry_type_select_offers_interest_and_fee_only(self):
        create_goal(self.saver, 'Holiday', 1000)

        form = self.client.get(reverse('money_change')).context['entry_form']

        self.assertEqual(
            [label for _, label in form.fields['entry_type'].choices], ['Interest', 'Fee'],
        )

    def test_a_fee_post_redirects_and_takes_the_fee_across_the_goals(self):
        create_goal(self.saver, 'First', 500)
        create_goal(self.saver, 'Second', 500)

        response = self._post('fee', '3.00')

        self.assertRedirects(response, reverse('money_change'), fetch_redirect_response=False)
        self.assertEqual(sum(self.fee_rows().values_list('amount_minor', flat=True)), -300)
        self.assertContains(self.client.get(reverse('home')), 'Total: 7.00')

    def test_an_over_total_fee_rerenders_with_the_error_and_changes_no_balance(self):
        create_goal(self.saver, 'Holiday', 500)

        response = self._post('fee', '6.00')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The fee is more than the money in this place.')
        self.assertFalse(self.fee_rows().exists())
        self.assertContains(self.client.get(reverse('home')), 'Total: 5.00')

    def test_a_blank_time_is_refused_on_the_time_field_and_takes_no_fee(self):
        create_goal(self.saver, 'Holiday', 1000)

        response = self.client.post(
            reverse('entries'),
            {'entry_type': 'fee', 'amount': '1.00', 'place': default_place(self.saver).pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Enter the date and time.')
        self.assertFalse(self.fee_rows().exists())

    def test_a_partly_filled_time_is_refused_with_the_incomplete_message(self):
        create_goal(self.saver, 'Holiday', 1000)

        response = self.client.post(
            reverse('entries'),
            {
                'entry_type': 'fee', 'amount': '1.00', 'place': default_place(self.saver).pk,
                'occurred_at_0': 1,
            },
        )

        self.assertContains(response, 'Enter the full date and time.')
        self.assertFalse(self.fee_rows().exists())

    def test_an_unknown_entry_type_rerenders_and_writes_nothing(self):
        create_goal(self.saver, 'Holiday', 1000)

        response = self._post('bonus', '1.00')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.fee_rows().exists())
        self.assertFalse(self.interest_rows().exists())

    def test_an_interest_post_through_the_same_form_still_raises_the_balance(self):
        create_goal(self.saver, 'Holiday', 1000)

        response = self._post('interest', '0.50')

        self.assertRedirects(response, reverse('money_change'), fetch_redirect_response=False)
        self.assertEqual(sum(self.interest_rows().values_list('amount_minor', flat=True)), 50)
        self.assertFalse(self.fee_rows().exists())
        self.assertContains(self.client.get(reverse('home')), 'Total: 10.50')

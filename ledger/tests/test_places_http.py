from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from ledger import goals
from ledger.goals import format_local_time
from ledger.models import Place, Transaction
from ledger.places import retire_place
from ledger.tests.support import create_goal, fixture_now, make_entry, make_place, time_fields

User = get_user_model()


def days_ago(days: int):
    return fixture_now() - timedelta(days=days)


class PlacesPageTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='places-page-saver', password='unused')
        self.client.force_login(self.saver)

    def test_places_are_listed_with_status_links_and_no_add_form(self):
        make_place(self.saver, 'Wallet')
        old = make_place(self.saver, 'Old card')
        retire_place(self.saver, old.pk, days_ago(1))

        response = self.client.get(reverse('places_lookup'))

        content = response.content.decode()
        self.assertLess(content.index('Wallet'), content.index('Old card'))
        self.assertContains(response, 'Retire')
        self.assertContains(response, f'href="{reverse("place_reactivate", args=[old.pk])}"')
        self.assertNotContains(response, 'name="name"')
        self.assertNotContains(response, 'Add place')

    def test_the_page_does_not_accept_place_posts(self):
        response = self.client.post(reverse('places_lookup'), {'name': 'Sneaky'})

        self.assertEqual(response.status_code, 405)
        self.assertFalse(Place.objects.filter(name='Sneaky').exists())

    def test_anonymous_visitors_are_sent_to_login(self):
        self.client.logout()
        place = make_place(self.saver, 'Bank')

        for name, args in (
            ('places_lookup', []),
            ('place_retire', [place.pk]),
            ('place_reactivate', [place.pk]),
        ):
            with self.subTest(page=name):
                response = self.client.get(reverse(name, args=args))

                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse('login'), response['Location'])


class PlaceStatusPagesTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='status-saver', password='unused')
        self.other = User.objects.create_user(username='status-other', password='unused')
        self.client.force_login(self.saver)

    def _retire(self, place, when=None):
        return self.client.post(reverse('place_retire', args=[place.pk]), time_fields(when))

    def _reactivate(self, place, when=None):
        return self.client.post(reverse('place_reactivate', args=[place.pk]), time_fields(when))

    def _put_money(self, place, amount_minor=300):
        goal = create_goal(self.saver, 'Holiday')
        make_entry(
            goal=goal, place=place, kind=Transaction.Kind.DEPOSIT, amount_minor=amount_minor,
        )
        return goal

    def _retired_place(self, name='Cash', retired_days_ago=2):
        place = make_place(self.saver, name)
        retire_place(self.saver, place.pk, days_ago(retired_days_ago))
        return place

    def test_the_retire_page_shows_the_place_its_balance_and_the_retiring_label(self):
        place = make_place(self.saver, 'Cash')

        response = self.client.get(reverse('place_retire', args=[place.pk]))

        self.assertContains(response, 'Cash')
        self.assertContains(response, 'Balance: 0.00')
        self.assertContains(response, 'Retiring date and time')
        self.assertContains(response, 'Times are Polish local time.')
        self.assertNotContains(response, 'Reactivating date and time')

    def test_the_reactivate_page_shows_the_place_its_balance_and_the_reactivating_label(self):
        place = self._retired_place()

        response = self.client.get(reverse('place_reactivate', args=[place.pk]))

        self.assertContains(response, 'Cash')
        self.assertContains(response, 'Balance: 0.00')
        self.assertContains(response, 'Reactivating date and time')
        self.assertNotContains(response, 'Retiring date and time')

    def test_retiring_with_a_typed_time_redirects_to_the_lookup_and_stores_the_time(self):
        place = make_place(self.saver, 'Cash')
        typed = days_ago(1)

        response = self._retire(place, typed)

        self.assertRedirects(response, reverse('places_lookup'), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse('places_lookup')), 'Place retired.')
        place.refresh_from_db()
        self.assertEqual(place.retired_at, typed)

    def test_reactivating_with_a_typed_time_redirects_to_the_lookup_and_clears_retirement(self):
        place = self._retired_place(retired_days_ago=2)

        response = self._reactivate(place, days_ago(1))

        self.assertRedirects(response, reverse('places_lookup'), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse('places_lookup')), 'Place reactivated.')
        place.refresh_from_db()
        self.assertIsNone(place.retired_at)

    def test_a_blank_time_is_refused_on_the_field_and_the_page_is_shown_again(self):
        place = make_place(self.saver, 'Cash')
        retired = self._retired_place('Old')

        retire = self.client.post(reverse('place_retire', args=[place.pk]), {})
        reactivate = self.client.post(reverse('place_reactivate', args=[retired.pk]), {})

        for response in (retire, reactivate):
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.context['form'].errors['occurred_at'], ['Enter the date and time.'],
            )
        place.refresh_from_db()
        retired.refresh_from_db()
        self.assertIsNone(place.retired_at)
        self.assertIsNotNone(retired.retired_at)

    def test_a_future_time_is_refused_on_the_field(self):
        place = make_place(self.saver, 'Cash')
        retired = self._retired_place('Old')
        future = fixture_now() + timedelta(days=1)

        responses = (self._retire(place, future), self._reactivate(retired, future))

        for response in responses:
            self.assertEqual(response.status_code, 200)
            (message,) = response.context['form'].errors['occurred_at']
            self.assertRegex(
                message,
                r'^The time cannot be in the future\. It is now \d{2}-\d{2}-\d{4} \d{2}:\d{2}\.$',
            )
        place.refresh_from_db()
        retired.refresh_from_db()
        self.assertIsNone(place.retired_at)
        self.assertIsNotNone(retired.retired_at)

    def test_a_time_equal_to_the_previous_status_change_is_refused_on_the_field(self):
        opened = days_ago(3)
        place = make_place(self.saver, 'Cash', opened_at=opened)
        retired = self._retired_place('Old', retired_days_ago=2)

        retire = self._retire(place, opened)
        reactivate = self._reactivate(retired, days_ago(2))

        self.assertEqual(
            retire.context['form'].errors['occurred_at'],
            [f'Enter a time after {format_local_time(opened)}: Cash was opened then.'],
        )
        self.assertEqual(
            reactivate.context['form'].errors['occurred_at'],
            [
                f'Enter a time after {format_local_time(days_ago(2))}: '
                'the last status change of Old is then.',
            ],
        )
        place.refresh_from_db()
        self.assertIsNone(place.retired_at)

    def test_a_retire_earlier_than_the_places_latest_entry_is_refused_on_the_field(self):
        place = make_place(self.saver, 'Wallet', opened_at=days_ago(10))
        goal = create_goal(self.saver, 'Trip')
        goals.apply_movements(
            self.saver, {goal.pk: goals.Movement(place.pk, 100)}, {}, days_ago(8),
        )
        goals.apply_movements(
            self.saver, {}, {goal.pk: goals.Movement(place.pk, 100)}, days_ago(7),
        )

        response = self._retire(place, days_ago(9))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['form'].errors['occurred_at'],
            [
                f'Enter a time after {format_local_time(days_ago(7))}: '
                'the latest entry in Wallet is then.',
            ],
        )
        place.refresh_from_db()
        self.assertIsNone(place.retired_at)
        self.assertRedirects(
            self._retire(place, days_ago(6)), reverse('places_lookup'),
            fetch_redirect_response=False,
        )

    def test_a_retire_with_money_is_refused_and_shows_no_form(self):
        place = make_place(self.saver, 'Bank')
        self._put_money(place)

        page = self.client.get(reverse('place_retire', args=[place.pk]))
        post = self._retire(place)

        for response in (page, post):
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'Balance: 3.00')
            self.assertContains(
                response, 'This place still holds money, so it cannot be retired.',
            )
            self.assertNotContains(response, 'Retiring date and time')
        place.refresh_from_db()
        self.assertIsNone(place.retired_at)

    def test_the_lookup_disables_retire_for_a_place_that_holds_money(self):
        funded = make_place(self.saver, 'Bank')
        empty = make_place(self.saver, 'Wallet')
        self._put_money(funded)

        response = self.client.get(reverse('places_lookup'))

        self.assertContains(response, f'href="{reverse("place_retire", args=[empty.pk])}"')
        self.assertNotContains(response, f'href="{reverse("place_retire", args=[funded.pk])}"')
        rows = {row['name']: row for row in response.context['rows']}
        self.assertTrue(rows['Wallet']['retirable'])
        self.assertFalse(rows['Bank']['retirable'])

    def test_another_savers_place_returns_404_on_get_and_post_and_is_left_unchanged(self):
        active = make_place(self.other, 'Theirs')
        retired = make_place(self.other, 'Old theirs')
        retire_place(self.other, retired.pk, days_ago(2))

        for name, place, post in (
            ('place_retire', active, self._retire),
            ('place_reactivate', retired, self._reactivate),
        ):
            with self.subTest(page=name):
                self.assertEqual(
                    self.client.get(reverse(name, args=[place.pk])).status_code, 404,
                )
                self.assertEqual(post(place, days_ago(1)).status_code, 404)
        active.refresh_from_db()
        retired.refresh_from_db()
        self.assertIsNone(active.retired_at)
        self.assertIsNotNone(retired.retired_at)

    def test_retiring_a_retired_place_and_reactivating_an_active_one_return_404(self):
        active = make_place(self.saver, 'Cash')
        retired = self._retired_place('Old')

        for page in (
            reverse('place_retire', args=[retired.pk]),
            reverse('place_reactivate', args=[active.pk]),
        ):
            with self.subTest(page=page):
                self.assertEqual(self.client.get(page).status_code, 404)
                self.assertEqual(self.client.post(page, time_fields()).status_code, 404)

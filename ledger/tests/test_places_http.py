from datetime import UTC, datetime, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ledger.goals import create_goal
from ledger.models import Place, PlaceStatusEvent, Transaction
from ledger.places import create_place, retire_place
from ledger.tests.support import make_entry, make_place

User = get_user_model()


class PlacesPageTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='places-page-saver', password='unused')
        self.other = User.objects.create_user(username='places-page-other', password='unused')
        self.client.force_login(self.saver)

    def test_empty_page_says_there_are_no_places(self):
        response = self.client.get(reverse('places'))

        self.assertContains(response, 'You have no places yet.')

    def test_added_places_are_listed_in_creation_order(self):
        self.client.post(reverse('places'), {'name': 'Wallet'})
        response = self.client.post(reverse('places'), {'name': 'Bank'}, follow=True)

        content = response.content.decode()
        self.assertContains(response, 'Place added.')
        self.assertLess(content.index('Wallet'), content.index('Bank'))

    def test_duplicate_name_in_a_different_case_is_refused(self):
        create_place(self.saver, 'Bank')

        response = self.client.post(reverse('places'), {'name': 'BANK'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'You already have a place with this name.')
        self.assertEqual(Place.objects.filter(saver=self.saver).count(), 1)

    def test_retire_is_refused_while_money_is_held_and_the_place_stays_active(self):
        place = create_place(self.saver, 'Bank')
        goal = create_goal(self.saver, 'Holiday', 0)
        make_entry(
            goal=goal, place=place, kind=Transaction.Kind.DEPOSIT, amount_minor=300,
        )

        response = self.client.post(reverse('place_retire', args=[place.pk]), follow=True)

        self.assertRedirects(response, reverse('places'))
        self.assertContains(response, 'This place still holds money, so it cannot be retired.')
        self.assertContains(response, '3.00')
        place.refresh_from_db()
        self.assertIsNone(place.retired_at)

    def test_retire_in_the_minute_the_place_opened_is_refused_with_a_message(self):
        opened = datetime(2025, 6, 1, 12, 0, tzinfo=UTC)
        place = make_place(self.saver, 'Cash', opened_at=opened)

        with mock.patch('django.utils.timezone.now', return_value=opened):
            response = self.client.post(reverse('place_retire', args=[place.pk]), follow=True)

        self.assertContains(
            response, 'The time must be later than the last status change of Cash.',
        )
        place.refresh_from_db()
        self.assertIsNone(place.retired_at)

    def test_retire_then_reactivate_moves_the_place_between_states(self):
        place = make_place(self.saver, 'Cash')

        retired = self.client.post(reverse('place_retire', args=[place.pk]), follow=True)

        self.assertContains(retired, 'Place retired.')
        self.assertContains(retired, 'Retired')
        place.refresh_from_db()
        self.assertIsNotNone(place.retired_at)
        # Reactivating in the same minute as retiring is refused by design; move the retirement back
        # a day so this flow does not depend on how fast the two requests run.
        earlier = timezone.now() - timedelta(days=1)
        PlaceStatusEvent.objects.filter(place=place, kind=PlaceStatusEvent.Kind.RETIRED).update(
            occurred_at=earlier,
        )
        Place.objects.filter(pk=place.pk).update(retired_at=earlier)

        reactivated = self.client.post(
            reverse('place_reactivate', args=[place.pk]), follow=True,
        )

        self.assertContains(reactivated, 'Place reactivated.')
        self.assertNotContains(reactivated, 'Retired')
        place.refresh_from_db()
        self.assertIsNone(place.retired_at)

    def test_another_savers_places_return_404_and_are_left_unchanged(self):
        active = create_place(self.other, 'Theirs')
        retired = make_place(self.other, 'Old theirs')
        retire_place(self.other, retired.pk)

        self.assertEqual(
            self.client.post(reverse('place_retire', args=[active.pk])).status_code, 404,
        )
        self.assertEqual(
            self.client.post(reverse('place_reactivate', args=[retired.pk])).status_code, 404,
        )
        active.refresh_from_db()
        retired.refresh_from_db()
        self.assertIsNone(active.retired_at)
        self.assertIsNotNone(retired.retired_at)

    def test_anonymous_visitors_are_sent_to_login_and_create_nothing(self):
        self.client.logout()

        get = self.client.get(reverse('places'))
        post = self.client.post(reverse('places'), {'name': 'Sneaky'})

        for response in (get, post):
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse('login'), response['Location'])
        self.assertFalse(Place.objects.filter(name='Sneaky').exists())

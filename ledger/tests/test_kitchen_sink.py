from django.test import TestCase, override_settings
from django.urls import reverse

STATE_HEADINGS = [
    "Default",
    "Hover",
    "Focus-visible",
    "Disabled",
    "Error",
    "Empty",
    "Loading",
]


class KitchenSinkTests(TestCase):
    @override_settings(DEBUG=False)
    def test_the_page_is_not_found_when_debug_is_off(self):
        response = self.client.get(reverse("kitchen-sink"))

        self.assertEqual(response.status_code, 404)

    @override_settings(DEBUG=True)
    def test_the_page_shows_all_seven_state_headings_when_debug_is_on(self):
        response = self.client.get(reverse("kitchen-sink"))

        self.assertEqual(response.status_code, 200)
        for heading in STATE_HEADINGS:
            self.assertContains(response, f"<h2>{heading}</h2>", html=True)

    @override_settings(DEBUG=True)
    def test_the_loading_state_is_marked_not_applicable_with_its_reason(self):
        response = self.client.get(reverse("kitchen-sink"))

        self.assertContains(response, "N/A: server-rendered page, no async loading.")

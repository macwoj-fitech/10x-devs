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

    @override_settings(DEBUG=True)
    def test_the_dashboard_sample_shows_goal_rows_with_a_close_action(self):
        response = self.client.get(reverse("kitchen-sink"))

        self.assertContains(response, "Close")
        self.assertContains(response, "Total:")

    @override_settings(DEBUG=True)
    def test_the_bottom_action_group_lists_the_four_actions_in_order(self):
        response = self.client.get(reverse("kitchen-sink"))

        content = response.content.decode()
        positions = [
            content.index(label)
            for label in ("Add goal/place", "Record money change", "Sign out", "Change password")
        ]
        self.assertEqual(positions, sorted(positions))

    @override_settings(DEBUG=True)
    def test_the_create_form_and_money_cards_follow_the_dashboard_and_the_notice_is_shown(self):
        response = self.client.get(reverse("kitchen-sink"))

        content = response.content.decode()
        positions = [
            content.index("Change password"),
            content.index("Create goal"),
            content.index("Deposit or withdraw"),
            content.index("Add interest or fee"),
        ]
        self.assertEqual(positions, sorted(positions))
        self.assertContains(response, "Creation date and time")
        self.assertContains(response, "Goal created.")
        self.assertContains(response, "Create a goal before recording money changes.")

    @override_settings(DEBUG=True)
    def test_the_money_tables_show_a_place_column_and_an_interest_fee_row(self):
        response = self.client.get(reverse("kitchen-sink"))

        content = response.content.decode()
        movements = content[content.index("Deposit or withdraw"):]
        entry = content[content.index("Add interest or fee"):]
        self.assertLess(movements.index("<th>Place</th>"), movements.index("<th>Amount</th>"))
        labels = ("Interest/Fee", "Place", "Amount")
        positions = [entry.index(f"<th>{label}</th>") for label in labels]
        self.assertEqual(positions, sorted(positions))

import json
from datetime import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from ledger import goals
from ledger.admin_identity import sync_admin_account
from ledger.forms import ENTRY_TIME_ZONE, HistoryFilterForm
from ledger.history import HistoryFilter, build_history, history_json
from ledger.places import polish_today, retire_place
from ledger.tests.support import make_place
from ledger.tests.test_admin_identity import TEST_PASSWORD, TEST_USERNAME

User = get_user_model()

ALL_BOXES = {'place_actions': 'on', 'goal_actions': 'on', 'money_changes': 'on'}
SHOW_ALL = {'places': 'all', 'goals': 'all', **ALL_BOXES}


def polish(day: int, hour: int = 0, minute: int = 0) -> datetime:
    """A time on 2025-01-<day>, typed as Polish local time."""
    return datetime(2025, 1, day, hour, minute, tzinfo=ENTRY_TIME_ZONE)


def date_parts(prefix: str, day: int, month: int, year: int) -> dict[str, int]:
    return {f'{prefix}_0': day, f'{prefix}_1': month, f'{prefix}_2': year}


class HistoryHttpTestCase(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='history-http-saver', password='unused')
        self.other = User.objects.create_user(username='history-http-other', password='unused')
        self.client.force_login(self.saver)
        self.bank = make_place(self.saver, 'Bank', polish(1, 8))
        self.old = make_place(self.saver, 'Old card', polish(1, 8))
        self.holiday = goals.create_goal(self.saver, 'Holiday', polish(1, 9))

    def get(self, name='history', **query):
        return self.client.get(reverse(name), query)


class HistoryAccessTests(TestCase):
    def test_anonymous_visitors_are_sent_to_login(self):
        for name in ('history', 'history_download'):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))

                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse('login'), response['Location'])

    @override_settings(
        ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD, SECURE_SSL_REDIRECT=False,
    )
    def test_the_protected_admin_gets_403(self):
        User.objects.all().delete()
        sync_admin_account('default')
        self.client.force_login(User.objects.get(username=TEST_USERNAME))

        for name in ('history', 'history_download'):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)


class HistoryFormTests(HistoryHttpTestCase):
    def test_the_first_visit_shows_the_form_with_every_category_ticked_and_no_results(self):
        response = self.get()

        form = response.context['form']
        self.assertFalse(form.is_bound)
        self.assertTrue(all(form[name].value() for name in ALL_BOXES))
        self.assertFalse(form['include_earlier_active_history'].value())
        self.assertTrue(response.context['can_submit'])
        self.assertContains(response, 'Show places')
        self.assertNotContains(response, 'Goals balance summary')

    def test_the_server_greys_out_the_id_lists_and_the_fourth_box_on_first_render(self):
        form = self.get().context['form']

        self.assertTrue(form.fields['place'].disabled)
        self.assertTrue(form.fields['goal'].disabled)
        self.assertTrue(form.fields['include_earlier_active_history'].disabled)

    def test_a_greyed_out_id_list_shows_the_label_of_its_mode_list(self):
        cases = (('all', 'All'), ('all_active', 'All active'), ('all_retired', 'All retired'))
        for mode, label in cases:
            with self.subTest(mode=mode):
                form = self.get(**{**SHOW_ALL, 'places': mode, 'goals': mode.replace(
                    'active', 'open').replace('retired', 'closed')}).context['form']

                self.assertTrue(form.fields['place'].disabled)
                self.assertEqual(form.fields['place'].choices[0], ('', label))
                self.assertEqual(
                    form.fields['goal'].choices[0], ('', label.replace('active', 'open').replace(
                        'retired', 'closed')),
                )

    def test_a_select_mode_lists_only_real_options_for_its_id_list(self):
        form = self.get(**{**SHOW_ALL, 'places': 'select_active', 'place': self.bank.pk}).context[
            'form'
        ]

        self.assertNotIn('', [value for value, _ in form.fields['place'].choices])

    def test_select_modes_with_nothing_to_select_stay_listed_but_disabled(self):
        response = self.get()
        form = response.context['form']

        # Nothing is retired and no goal is closed; both "Select" modes of that status are greyed.
        self.assertEqual(form.fields['places'].widget.disabled_values, {'select_retired'})
        self.assertEqual(form.fields['goals'].widget.disabled_values, {'select_closed'})
        self.assertContains(response, 'Select retired')
        self.assertContains(response, 'Select closed')
        html = response.content.decode()
        self.assertRegex(html, r'<option value="select_retired"[^>]*disabled')
        self.assertNotRegex(html, r'<option value="select_active"[^>]*disabled')

    def test_a_select_mode_is_enabled_once_something_has_that_status(self):
        retire_place(self.saver, self.old.pk, polish(2, 8))

        form = self.get().context['form']

        self.assertEqual(form.fields['places'].widget.disabled_values, frozenset())

    def test_select_active_is_disabled_when_every_place_is_retired(self):
        retire_place(self.saver, self.bank.pk, polish(2, 8))
        retire_place(self.saver, self.old.pk, polish(2, 8))

        form = self.get().context['form']

        self.assertEqual(form.fields['places'].widget.disabled_values, {'select_active'})

    def test_the_fourth_box_is_enabled_only_for_the_active_place_modes(self):
        cases = {
            'all': True, 'all_active': False, 'all_retired': True,
            'select_active': False, 'select_retired': True,
        }
        for mode, disabled in cases.items():
            with self.subTest(places=mode):
                query = {**SHOW_ALL, 'places': mode}
                if mode.startswith('select_'):
                    query['place'] = self.bank.pk
                form = self.get(**query).context['form']

                self.assertEqual(form.fields['include_earlier_active_history'].disabled, disabled)

    def test_a_select_mode_enables_its_id_list(self):
        form = self.get(**{**SHOW_ALL, 'goals': 'select_open', 'goal': self.holiday.pk}).context[
            'form'
        ]

        self.assertFalse(form.fields['goal'].disabled)
        self.assertTrue(form.fields['place'].disabled)

    def test_the_fourth_box_is_not_passed_on_outside_the_active_place_modes(self):
        retire_place(self.saver, self.old.pk, polish(2, 8))
        cases = {
            'all': (None, False),
            'all_retired': (None, False),
            'select_retired': (self.old.pk, False),
            'all_active': (None, True),
            'select_active': (self.bank.pk, True),
        }
        for mode, (place_id, passed_on) in cases.items():
            with self.subTest(places=mode):
                data = {**SHOW_ALL, 'places': mode, 'include_earlier_active_history': 'on'}
                if place_id:
                    data['place'] = place_id
                form = HistoryFilterForm(data, saver=self.saver)

                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.to_filter().include_earlier_active_history, passed_on)

    def test_no_category_box_is_an_error_and_shows_no_results_even_with_the_fourth_box(self):
        response = self.get(places='all_active', goals='all', include_earlier_active_history='on')

        self.assertContains(response, 'Tick at least one of')
        self.assertNotContains(response, 'Goals balance summary')
        self.assertFalse(response.context['can_submit'])

    def test_download_with_no_category_box_shows_the_page_with_the_error(self):
        response = self.get('history_download', places='all', goals='all')

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('Content-Disposition', response)
        self.assertContains(response, 'Tick at least one of')

    def test_date_from_after_date_to_is_an_error(self):
        query = {
            **SHOW_ALL,
            **date_parts('date_from', 5, 1, 2025),
            **date_parts('date_to', 2, 1, 2025),
        }

        response = self.get(**query)

        self.assertContains(response, 'Date to cannot be before date from.')
        self.assertNotContains(response, 'Goals balance summary')

    def test_another_savers_place_or_goal_is_refused(self):
        foreign_place = make_place(self.other, 'Foreign bank', polish(1, 8))
        foreign_goal = goals.create_goal(self.other, 'Foreign goal', polish(1, 9))
        cases = (
            {'places': 'select_active', 'place': foreign_place.pk},
            {'goals': 'select_open', 'goal': foreign_goal.pk},
        )
        for extra in cases:
            with self.subTest(extra=extra):
                response = self.get(**{**SHOW_ALL, **extra})

                self.assertContains(response, 'Select a valid choice')
                self.assertNotContains(response, 'Goals balance summary')
                self.assertNotContains(response, 'Foreign')

    def test_a_select_mode_needs_an_id_with_the_matching_status_now(self):
        retire_place(self.saver, self.old.pk, polish(2, 8))
        cases = (
            ({'places': 'select_active', 'place': self.old.pk}, 'Choose an active place.'),
            ({'places': 'select_retired', 'place': self.bank.pk}, 'Choose a retired place.'),
            ({'places': 'select_active'}, 'Choose a place.'),
            ({'goals': 'select_closed', 'goal': self.holiday.pk}, 'Choose a closed goal.'),
        )
        for extra, message in cases:
            with self.subTest(extra=extra):
                response = self.get(**{**SHOW_ALL, **extra})

                self.assertContains(response, message)
                self.assertNotContains(response, 'Goals balance summary')


class HistoryShowTests(HistoryHttpTestCase):
    def setUp(self):
        super().setUp()
        goals.apply_movements(
            self.saver, {self.holiday.pk: goals.Movement(self.bank.pk, 10000)}, {}, polish(2, 10),
            message='Pay slip',
        )
        goals.apply_movements(
            self.saver, {}, {self.holiday.pk: goals.Movement(self.bank.pk, 3000)}, polish(2, 11),
            message='Cash out',
        )

    def test_show_renders_the_days_newest_first_with_lines_latest_first_then_the_summaries(self):
        content = self.get(**SHOW_ALL).content.decode()

        order = [
            '02-01-2025', 'Cash out', 'Pay slip', 'Goals balance summary',
            'Places balance summary', '01-01-2025',
        ]
        positions = [content.index(text) for text in order]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('70.00', content[content.index('Goals balance summary'):])

    def test_the_lines_table_has_its_columns_in_order(self):
        content = self.get(**SHOW_ALL).content.decode()

        day = content[content.index('02-01-2025'):]
        columns = ['Time', 'Type', 'Goal', 'Place', 'Action', 'Amount', 'Message']
        positions = [day.index(column) for column in columns]
        self.assertEqual(positions, sorted(positions))

    def test_goal_and_place_actions_show_a_dash_for_the_columns_they_do_not_have(self):
        retire_place(self.saver, self.old.pk, polish(3, 8))

        days = self.get(**SHOW_ALL).context['days']

        lines = [line for day in days for line in day['lines']]
        by_action = {line['action']: line for line in lines if line['type'] != 'Money change'}
        dash = '\u2014'
        goal_open = next(line for line in lines if line['action'] == 'open' and
                         line['goal'] == 'Holiday')
        self.assertEqual((goal_open['place'], goal_open['amount']), (dash, dash))
        place_retire = by_action['retire']
        self.assertEqual(
            (place_retire['goal'], place_retire['amount'], place_retire['message']),
            (dash, dash, ''),
        )
        deposit = next(line for line in lines if line['action'] == 'deposit')
        self.assertEqual((deposit['goal'], deposit['place'], deposit['amount']),
                         ('Holiday', 'Bank', '100.00'))

    def test_a_filter_with_no_matching_line_says_so(self):
        response = self.get(**{**SHOW_ALL, **date_parts('date_from', 1, 6, 2025)})

        self.assertContains(response, 'No history matches these filters.')

    def test_a_retired_place_can_be_selected_under_the_retired_modes(self):
        retire_place(self.saver, self.old.pk, polish(3, 8), message='Rate ended')

        response = self.get(**{**SHOW_ALL, 'places': 'select_retired', 'place': self.old.pk})

        self.assertContains(response, 'Rate ended')
        self.assertNotContains(response, 'Pay slip')


class HistoryDownloadTests(HistoryHttpTestCase):
    def setUp(self):
        super().setUp()
        goals.apply_movements(
            self.saver, {self.holiday.pk: goals.Movement(self.bank.pk, 10050)}, {}, polish(2, 10),
            message='Wypłata Łódź',
        )

    def test_download_is_a_json_attachment_with_an_ascii_filename(self):
        response = self.get('history_download', **SHOW_ALL)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json; charset=utf-8')
        disposition = response['Content-Disposition']
        self.assertEqual(
            disposition,
            f'attachment; filename="history-http-saver-history-{polish_today():%d-%m-%Y}.json"',
        )
        self.assertTrue(disposition.isascii())

    def test_a_username_outside_ascii_is_made_safe_in_the_filename(self):
        saver = User.objects.create_user(username='Zażółć gęślą', password='unused')
        self.client.force_login(saver)

        disposition = self.get('history_download', **SHOW_ALL)['Content-Disposition']

        self.assertEqual(
            disposition,
            f'attachment; filename="Za_____g__l_-history-{polish_today():%d-%m-%Y}.json"',
        )
        self.assertTrue(disposition.isascii())

    def test_the_body_parses_and_equals_the_serialized_history(self):
        response = self.get('history_download', **SHOW_ALL)

        body = response.content.decode('utf-8')
        parsed = json.loads(body)
        self.assertEqual(body, history_json(build_history(self.saver, HistoryFilter())))
        self.assertIn('Wypłata Łódź', body)
        self.assertIn('100.50', body)
        # One literal key, so the check does not rest on the serializer agreeing with itself.
        day = next(entry['02-01-2025'] for entry in parsed if '02-01-2025' in entry)
        money_change = next(line['10-00'] for line in day if '10-00' in line)['Money change']
        self.assertEqual(
            money_change['Holiday']['Bank']['deposit'], {'100.50': 'Wypłata Łódź'}
        )

    def test_download_follows_the_same_filters_as_show(self):
        query = {**SHOW_ALL, **date_parts('date_from', 3, 1, 2025)}

        response = self.get('history_download', **query)

        self.assertEqual(json.loads(response.content), [])


class HistoryHomeLinkTests(HistoryHttpTestCase):
    def test_home_links_to_history(self):
        response = self.client.get(reverse('home'))

        self.assertContains(response, 'History')
        self.assertContains(response, f'href="{reverse("history")}"')

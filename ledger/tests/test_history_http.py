import json
from datetime import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from ledger import goals
from ledger.admin_identity import sync_admin_account
from ledger.forms import ENTRY_TIME_ZONE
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
        self.assertTrue(response.context['can_submit'])
        self.assertContains(response, 'Show places')
        self.assertNotContains(response, 'Goals balance summary')

    def test_the_server_greys_out_the_id_lists_on_first_render(self):
        form = self.get().context['form']

        self.assertTrue(form.fields['place'].disabled)
        self.assertTrue(form.fields['goal'].disabled)

    def test_a_greyed_out_id_list_shows_the_label_of_its_mode_list(self):
        cases = (
            ('all', 'All'), ('all_active', 'All active now'), ('all_retired', 'All retired now'),
        )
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
        self.assertContains(response, 'Select retired now')
        self.assertContains(response, 'Select closed now')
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

    def test_a_select_mode_enables_its_id_list(self):
        form = self.get(**{**SHOW_ALL, 'goals': 'select_open', 'goal': self.holiday.pk}).context[
            'form'
        ]

        self.assertFalse(form.fields['goal'].disabled)
        self.assertTrue(form.fields['place'].disabled)

    def test_the_status_options_say_now_and_keep_their_values(self):
        response = self.get()

        html = response.content.decode()
        options = {
            'all_active': 'All active now', 'all_retired': 'All retired now',
            'select_active': 'Select active now', 'select_retired': 'Select retired now',
            'all_open': 'All open now', 'all_closed': 'All closed now',
            'select_open': 'Select open now', 'select_closed': 'Select closed now',
        }
        for value, label in options.items():
            with self.subTest(value=value):
                self.assertRegex(html, rf'<option value="{value}"[^>]*>\s*{label}\s*</option>')

    def test_the_page_has_no_earlier_history_checkbox(self):
        response = self.get(places='all_active', goals='all', **ALL_BOXES)

        self.assertNotContains(response, 'Include earlier history')

    def test_no_category_box_is_an_error_and_shows_no_results(self):
        response = self.get(places='all_active', goals='all')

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


class HistorySummaryTests(HistoryHttpTestCase):
    def setUp(self):
        super().setUp()
        goals.apply_movements(
            self.saver, {self.holiday.pk: goals.Movement(self.bank.pk, 10000)}, {}, polish(2, 10),
        )
        goals.apply_movements(
            self.saver, {}, {self.holiday.pk: goals.Movement(self.bank.pk, 3000)}, polish(2, 11),
        )

    @staticmethod
    def rows(day, key):
        return [
            tuple(row[name] for name in ('goal', 'place', 'amount') if name in row)
            + (('total',) if row.get('is_total') else ())
            for row in day[key]
        ]

    def test_rows_and_total_follow_what_is_listed(self):
        days = self.get(**SHOW_ALL).context['days']

        day_two, day_one = days
        # One place row for Holiday: no Total. Two places listed: a Total.
        self.assertEqual(self.rows(day_two, 'goal_rows'), [('Holiday', 'Bank', '70.00')])
        self.assertEqual(
            self.rows(day_two, 'place_rows'),
            [('Bank', '70.00'), ('Old card', '0.00'), ('Total', '70.00', 'total')],
        )
        # Holiday holds nothing on day 1: under All it gets the one-row placeholder, no Total.
        # Both places exist and are listed.
        self.assertEqual(self.rows(day_one, 'goal_rows'), [('Holiday', '\u2014', '0.00')])
        self.assertEqual(
            self.rows(day_one, 'place_rows'),
            [('Bank', '0.00'), ('Old card', '0.00'), ('Total', '0.00', 'total')],
        )

    def test_there_is_no_placeholder_when_the_places_are_not_all(self):
        for places in ('all_active', 'all_retired'):
            with self.subTest(places=places):
                days = self.get(places=places, goals='all', **ALL_BOXES).context['days']

                day_one = days[-1]
                self.assertEqual(self.rows(day_one, 'goal_rows'), [])

    def test_the_first_row_of_each_goal_block_is_marked_for_the_separators(self):
        goals.apply_movements(
            self.saver, {self.holiday.pk: goals.Movement(self.old.pk, 500)}, {}, polish(2, 12),
        )
        goals.create_goal(self.saver, 'Car', polish(2, 9))

        [day_two, _] = self.get(**SHOW_ALL).context['days']

        starts = [row['goal'] for row in day_two['goal_rows'] if row.get('is_goal_start')]
        self.assertEqual(starts, ['Holiday', 'Car'])
        named = [row['goal'] for row in day_two['goal_rows'] if row['goal']]
        self.assertEqual(starts, named)

    def test_a_goal_in_two_places_gets_a_bold_total(self):
        goals.apply_movements(
            self.saver, {self.holiday.pk: goals.Movement(self.old.pk, 500)}, {}, polish(2, 12),
        )

        [day_two, _] = self.get(**SHOW_ALL).context['days']

        self.assertEqual(
            self.rows(day_two, 'goal_rows'),
            [('Holiday', 'Bank', '70.00'), ('', 'Old card', '5.00'),
             ('', 'Total', '75.00', 'total')],
        )

    def test_all_retired_on_a_saver_with_no_retired_place_shows_both_summaries_empty(self):
        response = self.get(places='all_retired', goals='all', **ALL_BOXES)

        # Only the goal opening on day 1 is shown: the money changes sit in active places.
        self.assertContains(response, 'No goals to show.', count=1)
        self.assertContains(response, 'No places to show.', count=1)
        self.assertNotContains(response, 'Total')
        for day in response.context['days']:
            self.assertEqual((day['goal_rows'], day['place_rows']), ([], []))

    def test_the_download_for_that_filter_has_empty_summaries_and_no_total(self):
        response = self.get('history_download', places='all_retired', goals='all', **ALL_BOXES)

        body = response.content.decode()
        parsed = json.loads(body)
        self.assertEqual(len(parsed), 1)
        for day in parsed:
            [items] = day.values()
            self.assertEqual(items[-2:], [
                {'Goals balance summary': []}, {'Places balance summary': []},
            ])
        self.assertNotIn('Total', body)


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

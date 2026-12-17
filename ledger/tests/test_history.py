import json
from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from ledger import goals
from ledger.forms import ENTRY_TIME_ZONE
from ledger.history import HistoryFilter, build_history, history_json
from ledger.money import format_minor
from ledger.places import create_place, reactivate_place, retire_place
from ledger.tests.support import make_place

User = get_user_model()


def polish(day: int, hour: int = 0, minute: int = 0) -> datetime:
    """A time on 2025-01-<day>, typed as Polish local time."""
    return datetime(2025, 1, day, hour, minute, tzinfo=ENTRY_TIME_ZONE)


def jan(day: int) -> date:
    return date(2025, 1, day)


def history_filter(**overrides) -> HistoryFilter:
    return HistoryFilter(**overrides)


class FormatMinorTests(SimpleTestCase):
    def test_minor_units_become_exact_two_decimal_text(self):
        cases = {
            0: '0.00', 5: '0.05', 100: '1.00', 10050: '100.50', 110000: '1100.00',
            -50: '-0.50', -12345: '-123.45',
        }
        for minor, text in cases.items():
            with self.subTest(minor=minor):
                self.assertEqual(format_minor(minor), text)


class HistoryTestCase(TestCase):
    """Places A, B and C are opened on 1 January 08:00 and goals are created at 09:00."""

    def setUp(self):
        self.saver = User.objects.create_user(username='history-saver', password='unused')
        self.place_a = make_place(self.saver, 'place A', polish(1, 8))
        self.place_b = make_place(self.saver, 'place B', polish(1, 8))
        self.place_c = make_place(self.saver, 'place C', polish(1, 8))
        self.goal_1 = self.open_goal('goal 1')
        self.goal_2 = self.open_goal('goal 2')
        self.goal_3 = self.open_goal('goal 3')

    def open_goal(self, name, when=None, saver=None):
        return goals.create_goal(saver or self.saver, name, when or polish(1, 9))

    def deposit(self, goal, place, amount_minor, when, message='', saver=None):
        goals.apply_movements(
            saver or self.saver, {goal.pk: goals.Movement(place.pk, amount_minor)}, {}, when,
            message=message,
        )

    def withdraw(self, goal, place, amount_minor, when, message=''):
        goals.apply_movements(
            self.saver, {}, {goal.pk: goals.Movement(place.pk, amount_minor)}, when,
            message=message,
        )

    def history(self, **overrides):
        return build_history(self.saver, history_filter(**overrides))

    @staticmethod
    def kinds(day):
        """The lines of a day as (category, goal, place, action, amount, message)."""
        return [
            (
                line.category, line.goal_name, line.place_name, line.action, line.amount_minor,
                line.message,
            )
            for line in day.lines
        ]

    @staticmethod
    def goal_summary(day):
        """{goal: [(place, amount), ...] + [('Total', amount)]} in summary order."""
        return {
            row.goal_name: [(item.place_name, item.amount_minor) for item in row.places]
            + ([('Total', row.total_minor)] if row.total_minor is not None else [])
            for row in day.goal_summary
        }

    @staticmethod
    def place_summary(day):
        rows = [(row.place_name, row.amount_minor) for row in day.place_summary.rows]
        if day.place_summary.total_minor is not None:
            rows.append(('Total', day.place_summary.total_minor))
        return rows


class IndependentAxesTests(HistoryTestCase):
    def setUp(self):
        super().setUp()
        # goal 1 only ever used place B and is closed; goal 2 is opened with no money at all.
        self.deposit(self.goal_1, self.place_b, 5000, polish(2, 10))
        self.withdraw(self.goal_1, self.place_b, 5000, polish(2, 11))
        goals.close_goal(self.saver, self.goal_1.pk, polish(2, 12), message='done')

    def test_a_place_filter_does_not_hide_goal_actions(self):
        days = self.history(
            place_mode='select_active', place_id=self.place_a.pk, date_from=jan(2), date_to=jan(2),
        )

        [day] = days
        self.assertEqual(
            self.kinds(day),
            [('Goal action', 'goal 1 (closed on 2025-01-02)', None, 'close', None, 'done')],
        )

    def test_a_place_filter_still_shows_goal_openings_without_money(self):
        days = self.history(place_mode='select_active', place_id=self.place_a.pk)

        opened = {
            line.goal_name for day in days for line in day.lines if line.action == 'open'
            and line.category == 'Goal action'
        }
        self.assertEqual(opened, {'goal 1 (closed on 2025-01-02)', 'goal 2', 'goal 3'})

    def test_place_actions_follow_only_the_place_filter(self):
        days = self.history(place_mode='select_active', place_id=self.place_a.pk)

        places_opened = [
            line.place_name for day in days for line in day.lines
            if line.category == 'Place action'
        ]
        self.assertEqual(places_opened, ['place A'])

    def test_a_goal_filter_does_not_hide_place_actions_but_does_hide_other_goals(self):
        days = self.history(goal_mode='select_open', goal_id=self.goal_2.pk)

        lines = [line for day in days for line in day.lines]
        self.assertEqual(
            {line.place_name for line in lines if line.category == 'Place action'},
            {'place A', 'place B', 'place C'},
        )
        self.assertEqual(
            [line.goal_name for line in lines if line.category != 'Place action'], ['goal 2'],
        )

    def test_a_money_change_needs_both_its_goal_and_its_place_to_pass(self):
        days = self.history(
            place_mode='select_active', place_id=self.place_a.pk, goal_mode='all_closed',
        )

        money = [
            line for day in days for line in day.lines if line.category == 'Money change'
        ]
        self.assertEqual(money, [])
        days = self.history(
            place_mode='select_active', place_id=self.place_b.pk, goal_mode='all_closed',
        )
        money = [
            line.action for day in days for line in day.lines if line.category == 'Money change'
        ]
        self.assertEqual(money, ['withdrawal', 'deposit'])

    def test_the_category_boxes_gate_the_lines_but_not_the_summaries(self):
        full = self.history(date_from=jan(2), date_to=jan(2))
        only_places = self.history(
            date_from=jan(2), date_to=jan(2), goal_actions=False, money_changes=False,
        )

        self.assertEqual(only_places, [])
        only_money = self.history(
            date_from=jan(2), date_to=jan(2), goal_actions=False, place_actions=False,
        )
        [day] = only_money
        self.assertEqual([line.category for line in day.lines], ['Money change'] * 2)
        self.assertEqual(day.goal_summary, full[0].goal_summary)
        self.assertEqual(day.place_summary, full[0].place_summary)


class StatusNowTests(HistoryTestCase):
    def setUp(self):
        super().setUp()
        self.deposit(self.goal_1, self.place_a, 1000, polish(2, 10))
        self.deposit(self.goal_2, self.place_c, 2000, polish(2, 10))
        self.withdraw(self.goal_2, self.place_c, 2000, polish(2, 11))
        goals.close_goal(self.saver, self.goal_2.pk, polish(2, 12))
        retire_place(self.saver, self.place_c.pk, polish(2, 13))

    def lines(self, **overrides):
        return [line for day in self.history(**overrides) for line in day.lines]

    def test_all_closed_keeps_every_line_of_a_goal_that_is_closed_now(self):
        lines = self.lines(goal_mode='all_closed')

        self.assertEqual({line.goal_name for line in lines if line.goal_name},
                         {'goal 2 (closed on 2025-01-02)'})
        # The deposit predates the closing, yet it shows: the status is the one now.
        self.assertIn(
            'deposit',
            [line.action for line in lines if line.category == 'Money change'],
        )

    def test_all_open_leaves_the_closed_goal_out(self):
        lines = self.lines(goal_mode='all_open')

        self.assertEqual(
            {line.goal_name for line in lines if line.goal_name}, {'goal 1', 'goal 3'},
        )

    def test_all_retired_shows_only_the_place_retired_now(self):
        lines = self.lines(place_mode='all_retired')

        self.assertEqual({line.place_name for line in lines if line.place_name}, {'place C'})
        self.assertIn('retire', [line.action for line in lines])

    def test_all_active_leaves_the_retired_place_out(self):
        lines = self.lines(place_mode='all_active')

        self.assertEqual(
            {line.place_name for line in lines if line.place_name}, {'place A', 'place B'},
        )

    def test_a_select_mode_with_the_wrong_status_or_no_id_matches_nothing(self):
        self.assertEqual(
            self.lines(place_mode='select_active', place_id=self.place_c.pk, money_changes=False,
                       goal_actions=False),
            [],
        )
        self.assertEqual(self.lines(goal_mode='select_open', goal_id=None, place_actions=False), [])

    def test_a_reactivated_place_counts_as_active(self):
        reactivate_place(self.saver, self.place_c.pk, polish(3, 9))

        # Goal actions follow the goal filter only, so leave them out to see the place axis.
        lines = self.lines(place_mode='all_retired', goal_actions=False)

        self.assertEqual(lines, [])


class InterestSplitTests(HistoryTestCase):
    def setUp(self):
        super().setUp()
        self.deposit(self.goal_1, self.place_b, 5000, polish(2, 10))
        self.deposit(self.goal_2, self.place_b, 2500, polish(2, 10))
        goals.apply_interest(
            self.saver, self.place_b.pk, 750, polish(2, 11), message='Interest rate 5%',
        )

    def test_an_interest_is_one_line_per_receiving_goal_with_one_shared_message(self):
        [day] = self.history(date_from=jan(2), date_to=jan(2), goal_actions=False,
                             place_actions=False)

        interest = [row for row in self.kinds(day) if row[3] == 'interest']
        # Same entry and time: the later transaction (goal 2) is on top.
        self.assertEqual(
            interest,
            [
                ('Money change', 'goal 2', 'place B', 'interest', 250, 'Interest rate 5%'),
                ('Money change', 'goal 1', 'place B', 'interest', 500, 'Interest rate 5%'),
            ],
        )

    def test_a_goal_filter_leaves_only_that_goals_share(self):
        [day] = self.history(
            goal_mode='select_open', goal_id=self.goal_1.pk, date_from=jan(2), date_to=jan(2),
            goal_actions=False, place_actions=False,
        )

        self.assertEqual(
            self.kinds(day)[0],
            ('Money change', 'goal 1', 'place B', 'interest', 500, 'Interest rate 5%'),
        )
        self.assertEqual([row[3] for row in self.kinds(day)], ['interest', 'deposit'])

    def test_a_fee_amount_is_unsigned(self):
        goals.apply_fee(self.saver, self.place_b.pk, 300, polish(2, 12), message='bank fee')

        [day] = self.history(date_from=jan(2), date_to=jan(2), goal_actions=False,
                             place_actions=False)

        fees = [row for row in self.kinds(day) if row[3] == 'fee']
        self.assertEqual({row[4] for row in fees}, {200, 100})
        self.assertEqual({row[5] for row in fees}, {'bank fee'})


class OrderTests(HistoryTestCase):
    def test_lines_in_one_minute_are_ordered_by_the_later_entry_first(self):
        self.deposit(self.goal_1, self.place_a, 100, polish(2, 10))
        self.deposit(self.goal_2, self.place_b, 200, polish(2, 10))

        [day] = self.history(date_from=jan(2), date_to=jan(2))

        self.assertEqual([row[1] for row in self.kinds(day)], ['goal 2', 'goal 1'])

    def test_a_tie_across_kinds_follows_the_recording_order(self):
        self.deposit(self.goal_1, self.place_a, 100, polish(2, 10))
        goals.create_goal(self.saver, 'goal 4', polish(2, 10))
        create_place(self.saver, 'place D', polish(2, 10))

        [day] = self.history(date_from=jan(2), date_to=jan(2))

        self.assertEqual(
            [(row[0], row[3]) for row in self.kinds(day)],
            [('Place action', 'open'), ('Goal action', 'open'), ('Money change', 'deposit')],
        )

    def test_days_are_newest_first_and_lines_are_latest_first(self):
        self.deposit(self.goal_1, self.place_a, 100, polish(2, 9))
        self.deposit(self.goal_1, self.place_a, 200, polish(2, 15))
        self.deposit(self.goal_1, self.place_a, 300, polish(4, 8))

        days = self.history(goal_actions=False, place_actions=False)

        self.assertEqual([day.day for day in days], [jan(4), jan(2)])
        self.assertEqual([line.amount_minor for line in days[1].lines], [200, 100])

    def test_a_late_evening_line_belongs_to_its_polish_day(self):
        # 00:30 Polish time on the 3rd is 23:30 UTC on the 2nd; it must still land on the 3rd.
        self.deposit(self.goal_1, self.place_a, 100, polish(2, 23, 30))
        self.deposit(self.goal_1, self.place_a, 200, polish(3, 0, 30))

        days = self.history(goal_actions=False, place_actions=False)

        self.assertEqual([day.day for day in days], [jan(3), jan(2)])

    def test_only_days_with_a_shown_line_get_a_group(self):
        self.deposit(self.goal_1, self.place_a, 100, polish(3, 10))
        self.deposit(self.goal_1, self.place_a, 100, polish(5, 10))

        days = self.history(
            date_from=jan(2), date_to=jan(6), goal_actions=False, place_actions=False,
        )

        self.assertEqual([day.day for day in days], [jan(5), jan(3)])

    def test_no_lines_means_no_days(self):
        self.assertEqual(self.history(date_from=jan(20), date_to=jan(21)), [])

    def test_the_date_range_is_inclusive_at_both_ends(self):
        for day in (3, 4, 5, 6):
            self.deposit(self.goal_1, self.place_a, 100, polish(day, 10))

        def days(**overrides):
            return [
                day.day for day in self.history(
                    goal_actions=False, place_actions=False, **overrides,
                )
            ]

        self.assertEqual(days(date_from=jan(4), date_to=jan(5)), [jan(5), jan(4)])
        self.assertEqual(days(date_from=jan(5)), [jan(6), jan(5)])
        self.assertEqual(days(date_to=jan(4)), [jan(4), jan(3)])
        self.assertEqual(days(date_from=jan(4), date_to=jan(4)), [jan(4)])
        self.assertEqual(days(), [jan(6), jan(5), jan(4), jan(3)])

    def test_the_range_does_not_cut_the_balances_carried_in(self):
        self.deposit(self.goal_1, self.place_a, 1000, polish(2, 10))
        self.deposit(self.goal_1, self.place_a, 500, polish(4, 10))

        [day] = self.history(date_from=jan(4), date_to=jan(4), goal_actions=False,
                             place_actions=False)

        self.assertEqual(self.goal_summary(day)['goal 1'][0], ('place A', 1500))


class GoalSummaryTests(HistoryTestCase):
    def setUp(self):
        super().setUp()
        # goal 1: A 1100.00, B 505.00. goal 2 only in B. goal 3 deposited and withdrew earlier.
        self.deposit(self.goal_1, self.place_a, 110000, polish(2, 9))
        self.deposit(self.goal_1, self.place_b, 50500, polish(2, 9))
        self.deposit(self.goal_2, self.place_b, 1000, polish(2, 9))
        self.deposit(self.goal_3, self.place_a, 700, polish(2, 9))
        self.withdraw(self.goal_3, self.place_a, 700, polish(2, 10))

    def summary_on(self, day, **overrides):
        options = {'goal_actions': False, 'place_actions': False} | overrides
        days = self.history(date_from=jan(day), date_to=jan(day), **options)
        return self.goal_summary(days[0])

    def test_under_all_places_each_goal_gets_its_places_and_a_total(self):
        summary = self.summary_on(2)

        self.assertEqual(
            summary['goal 1'], [('place A', 110000), ('place B', 50500), ('Total', 160500)],
        )
        self.assertEqual(summary['goal 2'], [('place B', 1000), ('Total', 1000)])

    def test_a_goal_that_drops_to_zero_the_same_day_still_shows_that_place(self):
        summary = self.summary_on(2)

        self.assertEqual(summary['goal 3'], [('place A', 0), ('Total', 0)])

    def test_a_goal_without_any_place_line_shows_only_a_zero_total(self):
        self.deposit(self.goal_1, self.place_a, 100, polish(4, 10))

        summary = self.summary_on(4)

        self.assertEqual(summary['goal 3'], [('Total', 0)])

    def test_a_zero_balance_place_is_gone_the_day_after_it_dropped_to_zero(self):
        self.deposit(self.goal_1, self.place_a, 100, polish(3, 10))

        on_the_day = self.summary_on(2)
        next_day = self.summary_on(3)

        self.assertIn(('place A', 0), on_the_day['goal 3'])
        self.assertEqual(next_day['goal 3'], [('Total', 0)])

    def test_a_single_place_shows_that_place_without_a_total(self):
        summary = self.summary_on(2, place_mode='select_active', place_id=self.place_a.pk)

        self.assertEqual(summary['goal 1'], [('place A', 110000)])

    def test_a_single_place_leaves_out_goals_without_a_line_for_it(self):
        summary = self.summary_on(2, place_mode='select_active', place_id=self.place_a.pk)

        self.assertNotIn('goal 2', summary)
        # goal 3 changed place A that day (its balance is back to zero), so it is listed.
        self.assertEqual(summary['goal 3'], [('place A', 0)])

    def test_a_fresh_goal_shows_a_zero_total_under_all_and_is_left_out_under_one_place(self):
        goals.create_goal(self.saver, 'fresh', polish(5, 9))

        under_all = self.summary_on(5, goal_actions=True)
        under_a = self.summary_on(
            5, place_mode='select_active', place_id=self.place_a.pk, goal_actions=True,
        )

        self.assertEqual(under_all['fresh'], [('Total', 0)])
        self.assertEqual(under_all['goal 1'], [('place A', 110000), ('place B', 50500),
                                               ('Total', 160500)])
        self.assertNotIn('fresh', under_a)

    def test_a_goal_created_after_the_day_is_not_in_that_days_summary(self):
        goals.create_goal(self.saver, 'later', polish(6, 9))

        self.assertNotIn('later', self.summary_on(2))

    def test_a_goal_closed_on_the_day_is_included_and_is_gone_the_next_day(self):
        goals.close_goal(self.saver, self.goal_3.pk, polish(3, 9))
        self.deposit(self.goal_1, self.place_a, 100, polish(4, 10))

        on_the_day = self.summary_on(3, goal_mode='all_closed', goal_actions=True)
        next_day = self.summary_on(4)

        self.assertEqual(on_the_day, {'goal 3 (closed on 2025-01-03)': [('Total', 0)]})
        self.assertNotIn('goal 3 (closed on 2025-01-03)', next_day)

    def test_a_goal_filter_narrows_the_summary_to_that_goal(self):
        summary = self.summary_on(2, goal_mode='select_open', goal_id=self.goal_1.pk)

        self.assertEqual(list(summary), ['goal 1'])

    def test_all_retired_places_leave_the_goals_with_only_a_zero_total(self):
        retire_place(self.saver, self.place_c.pk, polish(3, 9))

        summary = self.summary_on(3, place_mode='all_retired', place_actions=True)

        self.assertEqual(summary['goal 1'], [('Total', 0)])


class PlaceSummaryTests(HistoryTestCase):
    def setUp(self):
        super().setUp()
        self.deposit(self.goal_1, self.place_a, 110000, polish(2, 9))
        self.deposit(self.goal_2, self.place_a, 10000, polish(2, 9))
        self.deposit(self.goal_2, self.place_b, 80550, polish(2, 9))
        # place C is retired on day 4, with the money gone (a retire needs an empty place).
        self.deposit(self.goal_3, self.place_c, 1000, polish(2, 9))
        self.withdraw(self.goal_3, self.place_c, 1000, polish(3, 9))
        retire_place(self.saver, self.place_c.pk, polish(4, 9), message='rate ended')
        self.deposit(self.goal_1, self.place_a, 100, polish(5, 9))

    def summary_on(self, day, **overrides):
        days = self.history(
            date_from=jan(day), date_to=jan(day), goal_actions=False, money_changes=False,
            **overrides,
        )
        return days

    def test_the_places_are_summed_over_all_goals_with_a_total(self):
        [day] = self.history(
            date_from=jan(2), date_to=jan(2), goal_actions=False, place_actions=False,
        )

        self.assertEqual(
            self.place_summary(day),
            [('place A', 120000), ('place B', 80550), ('place C', 1000), ('Total', 201550)],
        )

    def test_a_place_retired_on_the_day_is_listed_at_zero(self):
        # A retire is a place action, so the day exists only when place actions are shown.
        [day] = self.summary_on(4)

        self.assertEqual(
            self.place_summary(day),
            [('place A', 120000), ('place B', 80550), ('place C', 0), ('Total', 200550)],
        )

    def test_a_retired_place_is_gone_from_the_next_day(self):
        [day] = self.history(
            date_from=jan(5), date_to=jan(5), goal_actions=False, place_actions=False,
        )

        self.assertEqual(
            self.place_summary(day),
            [('place A', 120100), ('place B', 80550), ('Total', 200650)],
        )

    def test_a_place_summary_under_one_goal_counts_only_that_goals_balances(self):
        [day] = self.history(
            goal_mode='select_open', goal_id=self.goal_1.pk, date_from=jan(5), date_to=jan(5),
            goal_actions=False, place_actions=False,
        )

        # place B holds nothing of goal 1 and had no change that day, so it is left out.
        self.assertEqual(self.place_summary(day), [('place A', 110100), ('Total', 110100)])

    def test_a_place_with_a_zero_balance_and_no_change_is_left_out_under_one_goal(self):
        [day] = self.summary_on(4, goal_mode='select_open', goal_id=self.goal_1.pk)

        # place C was retired that day, but goal 1 holds nothing there and did not change it.
        self.assertEqual(self.place_summary(day), [('place A', 110000), ('Total', 110000)])

    def test_a_place_the_selected_goal_changed_that_day_is_listed_even_at_zero(self):
        [day] = self.history(
            goal_mode='select_open', goal_id=self.goal_3.pk, date_from=jan(3), date_to=jan(3),
            goal_actions=False, place_actions=False,
        )

        self.assertEqual(self.place_summary(day), [('place C', 0), ('Total', 0)])

    def test_one_place_selected_shows_that_place_without_a_total(self):
        [day] = self.history(
            place_mode='select_active', place_id=self.place_a.pk, date_from=jan(5),
            date_to=jan(5),
        )

        self.assertEqual(self.place_summary(day), [('place A', 120100)])

    def test_a_place_opened_after_the_day_is_not_listed(self):
        create_place(self.saver, 'place D', polish(6, 9))

        [day] = self.history(
            date_from=jan(5), date_to=jan(5), goal_actions=False, place_actions=False,
        )

        self.assertNotIn('place D', [name for name, _ in self.place_summary(day)])

    def test_a_reactivated_place_is_listed_again(self):
        reactivate_place(self.saver, self.place_c.pk, polish(6, 9))
        self.deposit(self.goal_1, self.place_a, 100, polish(7, 9))

        [on_the_day] = self.summary_on(6)
        [after] = self.history(
            date_from=jan(7), date_to=jan(7), goal_actions=False, place_actions=False,
        )

        self.assertIn('place C', [name for name, _ in self.place_summary(on_the_day)])
        self.assertIn('place C', [name for name, _ in self.place_summary(after)])

    def test_another_savers_data_never_appears(self):
        other = User.objects.create_user(username='other-saver', password='unused')
        other_place = make_place(other, 'other place', polish(1, 8))
        other_goal = self.open_goal('other goal', polish(1, 9), saver=other)
        self.deposit(other_goal, other_place, 99900, polish(2, 10), message='secret', saver=other)

        days = self.history()
        text = history_json(days)

        self.assertNotIn('other', text)
        self.assertNotIn('secret', text)
        self.assertEqual(
            build_history(other, history_filter(date_from=jan(2), date_to=jan(2)))[0].lines[0]
            .goal_name,
            'other goal',
        )


class HistoryJsonTests(HistoryTestCase):
    """One day built like the history.json example, then exported."""

    def setUp(self):
        super().setUp()
        # Before the day: goal 1 holds A 1000.00 and B 500.00; goal 2 holds A 100.00 and
        # B 250.00; goal 3 deposited and withdrew 50.00 in A.
        self.deposit(self.goal_1, self.place_a, 100000, polish(9, 9))
        self.deposit(self.goal_1, self.place_b, 50000, polish(9, 9))
        self.deposit(self.goal_2, self.place_a, 10000, polish(9, 9))
        self.deposit(self.goal_2, self.place_b, 25000, polish(9, 9))
        self.deposit(self.goal_3, self.place_a, 5000, polish(9, 9))
        self.withdraw(self.goal_3, self.place_a, 5000, polish(9, 10))
        # The day itself.
        self.deposit(
            self.goal_1, self.place_a, 10000, polish(10, 10), message='Deposit for some reason',
        )
        goals.apply_interest(
            self.saver, self.place_b.pk, 750, polish(10, 11), message='Interest rate 5%',
        )
        goals.close_goal(
            self.saver, self.goal_3.pk, polish(10, 12),
            message='Goal achieved, money withdrawn on 9 January',
        )
        retire_place(
            self.saver, self.place_c.pk, polish(10, 13), message='Promotional rate finished',
        )

    def export(self, **overrides):
        days = self.history(date_from=jan(10), date_to=jan(10), **overrides)
        return history_json(days)

    def test_the_file_has_the_structure_of_history_json(self):
        text = self.export()

        parsed = json.loads(text, parse_float=Decimal)

        self.assertEqual(parsed, [
            {'10-01-2025': [
                {'13-00': {'Place action': {
                    'place C': {'retire': 'Promotional rate finished'},
                }}},
                {'12-00': {'Goal action': {
                    'goal 3 (closed on 2025-01-10)': {
                        'close': 'Goal achieved, money withdrawn on 9 January',
                    },
                }}},
                {'11-00': {'Money change': {
                    'goal 2': {'place B': {'interest': {'2.50': 'Interest rate 5%'}}},
                }}},
                {'11-00': {'Money change': {
                    'goal 1': {'place B': {'interest': {'5.00': 'Interest rate 5%'}}},
                }}},
                {'10-00': {'Money change': {
                    'goal 1': {'place A': {'deposit': {'100.00': 'Deposit for some reason'}}},
                }}},
                {'Goals balance summary': [
                    {'goal 1': [
                        {'place A': Decimal('1100.00')},
                        {'place B': Decimal('505.00')},
                        {'Total': Decimal('1605.00')},
                    ]},
                    {'goal 2': [
                        {'place A': Decimal('100.00')},
                        {'place B': Decimal('252.50')},
                        {'Total': Decimal('352.50')},
                    ]},
                    {'goal 3 (closed on 2025-01-10)': [{'Total': Decimal('0.00')}]},
                ]},
                {'Places balance summary': [
                    {'place A': Decimal('1200.00')},
                    {'place B': Decimal('757.50')},
                    {'place C': Decimal('0.00')},
                    {'Total': Decimal('1957.50')},
                ]},
            ]},
        ])

    def test_line_amounts_are_string_keys_and_summaries_are_exact_number_tokens(self):
        text = self.export()

        self.assertIn('"100.00": "Deposit for some reason"', text)
        self.assertIn('"place A": 1100.00', text)
        self.assertIn('"Total": 0.00', text)
        self.assertNotIn('1100.0,', text)
        self.assertNotIn('"1100.00"', text)

    def test_a_single_place_export_has_no_totals(self):
        text = self.export(place_mode='select_active', place_id=self.place_a.pk)

        summaries = json.loads(text, parse_float=Decimal)[0]['10-01-2025'][-2:]
        self.assertEqual(summaries, [
            {'Goals balance summary': [
                {'goal 1': [{'place A': Decimal('1100.00')}]},
                {'goal 2': [{'place A': Decimal('100.00')}]},
            ]},
            {'Places balance summary': [{'place A': Decimal('1200.00')}]},
        ])
        self.assertNotIn('Total', text)

    def test_the_file_keeps_polish_names_readable_and_escapes_quotes(self):
        goals.create_goal(self.saver, 'Wakacje w Łodzi "żółw"', polish(11, 9), message='zażółć')

        text = history_json(self.history(date_from=jan(11), date_to=jan(11)))

        self.assertIn('Wakacje w Łodzi', text)
        self.assertIn('żółć', text)
        self.assertNotIn('\\u', text)
        parsed = json.loads(text, parse_float=Decimal)
        self.assertEqual(
            parsed[0]['11-01-2025'][0],
            {'09-00': {'Goal action': {'Wakacje w Łodzi "żółw"': {'open': 'zażółć'}}}},
        )

    def test_an_empty_history_is_an_empty_list(self):
        self.assertEqual(json.loads(history_json([])), [])

    def test_a_blank_message_is_an_empty_string(self):
        goals.create_goal(self.saver, 'plain', polish(11, 9))

        parsed = json.loads(history_json(self.history(date_from=jan(11), date_to=jan(11))))

        self.assertEqual(
            parsed[0]['11-01-2025'][0], {'09-00': {'Goal action': {'plain': {'open': ''}}}},
        )


class EarlierActiveHistoryTests(HistoryTestCase):
    """Place B is retired on day 3 and reactivated on day 4, so its current period starts then.

    place A is never retired and place C is retired now. Goal actions are not narrowed.
    """

    def setUp(self):
        super().setUp()
        self.deposit(self.goal_1, self.place_a, 50000, polish(2, 10))
        self.deposit(self.goal_1, self.place_b, 100000, polish(2, 10))
        self.deposit(self.goal_2, self.place_c, 70000, polish(2, 10))
        goals.create_goal(self.saver, 'goal 4', polish(2, 12))
        self.withdraw(self.goal_1, self.place_b, 100000, polish(3, 8))
        self.withdraw(self.goal_2, self.place_c, 70000, polish(3, 8))
        retire_place(self.saver, self.place_b.pk, polish(3, 9), message='pause')
        retire_place(self.saver, self.place_c.pk, polish(3, 9), message='gone')
        goals.close_goal(self.saver, self.goal_2.pk, polish(3, 12))
        reactivate_place(self.saver, self.place_b.pk, polish(4, 9), message='back')
        self.deposit(self.goal_1, self.place_b, 30000, polish(4, 10))
        self.deposit(self.goal_1, self.place_b, 20000, polish(5, 10))

    def days_by_number(self, **overrides):
        return {day.day.day: day for day in self.history(**overrides)}

    def select_b(self, **overrides):
        return {'place_mode': 'select_active', 'place_id': self.place_b.pk, **overrides}

    def test_the_option_is_off_by_default(self):
        self.assertIs(HistoryFilter().include_earlier_active_history, False)

    def test_unticked_an_active_place_shows_only_its_current_period(self):
        days = self.days_by_number(**self.select_b(goal_actions=False))

        self.assertEqual(list(days), [5, 4])
        self.assertEqual(
            [(row[0], row[2], row[3]) for row in self.kinds(days[4])],
            [('Money change', 'place B', 'deposit'), ('Place action', 'place B', 'reactivate')],
        )
        self.assertEqual(days[4].lines[1].message, 'back')
        self.assertEqual([row[4] for row in self.kinds(days[5])], [20000])

    def test_ticked_restores_the_whole_history_of_the_active_place(self):
        days = self.days_by_number(
            **self.select_b(goal_actions=False, include_earlier_active_history=True),
        )

        self.assertEqual(list(days), [5, 4, 3, 2, 1])
        self.assertEqual([row[3] for row in self.kinds(days[3])], ['retire', 'withdrawal'])
        self.assertEqual([row[3] for row in self.kinds(days[2])], ['deposit'])
        self.assertEqual([row[3] for row in self.kinds(days[1])], ['open'])

    def test_a_never_retired_place_is_not_narrowed(self):
        select_a = {'place_mode': 'select_active', 'place_id': self.place_a.pk}

        unticked = self.history(**select_a)
        ticked = self.history(**select_a, include_earlier_active_history=True)

        self.assertEqual(unticked, ticked)
        self.assertEqual(
            [row[3] for day in unticked for row in self.kinds(day) if row[0] == 'Place action'],
            ['open'],
        )

    def test_a_place_retired_now_is_not_shown_as_active_either_way(self):
        for ticked in (False, True):
            with self.subTest(ticked=ticked):
                select_c = self.history(
                    place_mode='select_active', place_id=self.place_c.pk, goal_actions=False,
                    include_earlier_active_history=ticked,
                )
                all_active = self.history(
                    place_mode='all_active', include_earlier_active_history=ticked,
                )

                self.assertEqual(select_c, [])
                for day in all_active:
                    self.assertNotIn('place C', [line.place_name for line in day.lines])
                    self.assertNotIn('place C', [name for name, _ in self.place_summary(day)])

    def test_goal_actions_are_not_narrowed(self):
        only_goal_actions = {'place_actions': False, 'money_changes': False}

        unticked = self.history(**self.select_b(**only_goal_actions))
        ticked = self.history(
            **self.select_b(**only_goal_actions, include_earlier_active_history=True),
        )

        self.assertEqual(
            [line for day in unticked for line in day.lines],
            [line for day in ticked for line in day.lines],
        )
        self.assertEqual(
            sorted(line.goal_name for day in unticked for line in day.lines),
            # One opening each, plus the closing of goal 2.
            ['goal 1', 'goal 2 (closed on 2025-01-03)', 'goal 2 (closed on 2025-01-03)',
             'goal 3', 'goal 4'],
        )

    def test_the_summaries_leave_the_place_out_before_its_reactivation_day(self):
        days = self.days_by_number(place_mode='all_active')

        for number in (2, 3):
            with self.subTest(day=number):
                self.assertEqual(self.goal_summary(days[number])['goal 1'],
                                 [('place A', 50000), ('Total', 50000)])
                self.assertEqual(
                    self.place_summary(days[number]), [('place A', 50000), ('Total', 50000)],
                )

    def test_the_summaries_include_the_place_from_its_reactivation_day(self):
        days = self.days_by_number(place_mode='all_active')

        self.assertEqual(
            self.goal_summary(days[4])['goal 1'],
            [('place A', 50000), ('place B', 30000), ('Total', 80000)],
        )
        self.assertEqual(
            self.place_summary(days[4]),
            [('place A', 50000), ('place B', 30000), ('Total', 80000)],
        )
        self.assertEqual(
            self.place_summary(days[5]),
            [('place A', 50000), ('place B', 50000), ('Total', 100000)],
        )

    def test_ticked_the_summaries_count_the_place_on_every_day(self):
        days = self.days_by_number(place_mode='all_active', include_earlier_active_history=True)

        self.assertEqual(
            self.goal_summary(days[2])['goal 1'],
            [('place A', 50000), ('place B', 100000), ('Total', 150000)],
        )
        self.assertEqual(
            self.place_summary(days[2]),
            [('place A', 50000), ('place B', 100000), ('Total', 150000)],
        )

    def test_the_option_is_ignored_for_the_other_place_modes(self):
        selections = [
            {'place_mode': 'all'},
            {'place_mode': 'all_retired'},
            {'place_mode': 'select_retired', 'place_id': self.place_c.pk},
        ]
        for selection in selections:
            with self.subTest(**selection):
                unticked = self.history(**selection)
                ticked = self.history(**selection, include_earlier_active_history=True)

                self.assertEqual(unticked, ticked)
                self.assertNotEqual(unticked, [])
        # Both include the early history of place C, which is retired now.
        days = self.days_by_number(place_mode='all_retired')
        self.assertIn(2, days)
        # And "all" keeps place B's retired-period lines.
        self.assertIn(
            'retire',
            [row[3] for row in self.kinds(self.days_by_number(place_mode='all')[3])],
        )

    def test_a_single_active_place_has_no_total_and_no_rows_before_its_current_period(self):
        days = self.days_by_number(**self.select_b())

        self.assertEqual(days[4].place_summary.total_minor, None)
        self.assertEqual(self.place_summary(days[4]), [('place B', 30000)])
        self.assertEqual(self.goal_summary(days[4]), {'goal 1': [('place B', 30000)]})
        self.assertEqual(self.goal_summary(days[5]), {'goal 1': [('place B', 50000)]})
        for number in (1, 2, 3):
            with self.subTest(day=number):
                # These days exist only through goal actions; place B is not shown yet.
                self.assertEqual(self.place_summary(days[number]), [])
                self.assertIsNone(days[number].place_summary.total_minor)
                self.assertEqual(days[number].goal_summary, ())

    def test_the_date_range_narrows_on_top_of_the_current_period(self):
        before = self.history(
            **self.select_b(goal_actions=False), date_from=jan(1), date_to=jan(3),
        )
        after = self.days_by_number(**self.select_b(goal_actions=False), date_from=jan(4))
        before_ticked = self.history(
            **self.select_b(goal_actions=False, include_earlier_active_history=True),
            date_from=jan(1), date_to=jan(3),
        )

        self.assertEqual(before, [])
        self.assertEqual(list(after), [5, 4])
        self.assertEqual([day.day.day for day in before_ticked], [3, 2, 1])
        # The balance carried in from before the range still counts in the summary.
        self.assertEqual(self.place_summary(after[5]), [('place B', 50000)])

    def test_a_reactivation_on_the_day_of_older_lines_keeps_only_the_later_ones(self):
        place_d = make_place(self.saver, 'place D', polish(1, 8))
        self.deposit(self.goal_1, place_d, 10000, polish(6, 7))
        self.withdraw(self.goal_1, place_d, 10000, polish(6, 8))
        retire_place(self.saver, place_d.pk, polish(6, 9), message='off')
        reactivate_place(self.saver, place_d.pk, polish(6, 10), message='on')
        self.deposit(self.goal_1, place_d, 5000, polish(6, 11))
        select_d = {
            'place_mode': 'select_active', 'place_id': place_d.pk, 'goal_actions': False,
            'date_from': jan(6), 'date_to': jan(6),
        }

        [unticked] = self.history(**select_d)
        [ticked] = self.history(**select_d, include_earlier_active_history=True)

        self.assertEqual(
            [(row[3], row[5]) for row in self.kinds(unticked)],
            [('deposit', ''), ('reactivate', 'on')],
        )
        self.assertEqual(
            [row[3] for row in self.kinds(ticked)],
            ['deposit', 'reactivate', 'retire', 'withdrawal', 'deposit'],
        )
        # The place is shown in that day's summary, with the balance at the end of the day.
        self.assertEqual(self.goal_summary(unticked), {'goal 1': [('place D', 5000)]})
        self.assertEqual(self.place_summary(unticked), [('place D', 5000)])

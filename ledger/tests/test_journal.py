from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from ledger import goals
from ledger.accounts import delete_saver_account
from ledger.forms import GoalForm, MovementsForm
from ledger.models import Entry, PlaceStatusEvent, Transaction
from ledger.places import create_place, reactivate_place, retire_place
from ledger.tests.support import create_goal, make_place, next_minute, time_fields

User = get_user_model()
Kind = Entry.Kind


class JournalWriterTests(TestCase):
    """Every writer records exactly one Entry per action, with the message."""

    def setUp(self):
        self.saver = User.objects.create_user(username='journal-saver', password='unused')
        self.bank = make_place(self.saver, 'Bank')
        self.cash = make_place(self.saver, 'Cash')
        self.holiday = create_goal(self.saver, 'Holiday', 1000, place=self.bank)
        self.car = create_goal(self.saver, 'Car', 3000, place=self.bank)
        self.boat = create_goal(self.saver, 'Boat', 400, place=self.cash)

    def entries(self, kind, **filters):
        return Entry.objects.filter(saver=self.saver, kind=kind, **filters)

    def test_the_fixtures_write_one_entry_per_action(self):
        self.assertEqual(self.entries(Kind.PLACE_OPENED).count(), 2)
        self.assertEqual(self.entries(Kind.GOAL_OPENED).count(), 3)
        self.assertEqual(self.entries(Kind.DEPOSIT).count(), 3)
        self.assertEqual(Entry.objects.filter(saver=self.saver).count(), 8)

    def test_create_goal_writes_one_goal_opened_entry_with_the_message(self):
        when = next_minute()

        goal = goals.create_goal(self.saver, 'New', when, message='first goal')

        entry = self.entries(Kind.GOAL_OPENED, goal=goal).get()
        self.assertEqual(entry.message, 'first goal')
        self.assertEqual(entry.occurred_at, when)
        self.assertEqual(entry.occurred_at, goal.created_at)
        self.assertIsNone(entry.place)
        self.assertFalse(entry.transactions.exists())

    def test_the_message_defaults_to_blank(self):
        goals.create_goal(self.saver, 'New', next_minute())

        self.assertEqual(self.entries(Kind.GOAL_OPENED, goal__name='New').get().message, '')

    def test_close_goal_writes_one_goal_closed_entry_with_the_message(self):
        empty = create_goal(self.saver, 'Empty', 0)
        when = next_minute()

        goals.close_goal(self.saver, empty.pk, when, message='all done')

        entry = self.entries(Kind.GOAL_CLOSED).get()
        self.assertEqual((entry.goal, entry.message, entry.occurred_at), (empty, 'all done', when))
        self.assertIsNone(entry.place)

    def test_each_movement_gets_its_own_entry_carrying_the_message(self):
        # Different places, so the deposit and the withdrawal may share a minute.
        when = next_minute()
        before = Entry.objects.count()

        goals.apply_movements(
            self.saver,
            {self.holiday.pk: goals.Movement(self.bank.pk, 100)},
            {self.boat.pk: goals.Movement(self.cash.pk, 50)},
            when,
            message='salary split',
        )

        self.assertEqual(Entry.objects.count(), before + 2)
        deposit = self.entries(Kind.DEPOSIT, occurred_at=when).get()
        withdrawal = self.entries(Kind.WITHDRAWAL, occurred_at=when).get()
        self.assertEqual((deposit.message, withdrawal.message), ('salary split', 'salary split'))
        self.assertEqual((deposit.goal, deposit.place), (self.holiday, self.bank))
        self.assertEqual((withdrawal.goal, withdrawal.place), (self.boat, self.cash))
        [deposit_row] = deposit.transactions.all()
        [withdrawal_row] = withdrawal.transactions.all()
        self.assertEqual(
            (deposit_row.kind, deposit_row.amount_minor, deposit_row.occurred_at),
            (Transaction.Kind.DEPOSIT, 100, when),
        )
        self.assertEqual(
            (withdrawal_row.kind, withdrawal_row.amount_minor, withdrawal_row.occurred_at),
            (Transaction.Kind.WITHDRAWAL, -50, when),
        )

    def test_a_rejected_movement_writes_no_entry(self):
        before = Entry.objects.count()

        with self.assertRaises(goals.MovementRejected):
            goals.apply_movements(
                self.saver, {}, {self.boat.pk: goals.Movement(self.cash.pk, 401)},
                next_minute(), message='too much',
            )

        self.assertEqual(Entry.objects.count(), before)

    def test_interest_writes_one_entry_and_one_transaction_per_receiving_goal(self):
        entry = goals.apply_interest(
            self.saver, self.bank.pk, 400, next_minute(), message='quarter',
        )

        self.assertEqual(self.entries(Kind.INTEREST).get(), entry)
        self.assertEqual(entry.message, 'quarter')
        self.assertEqual((entry.place, entry.goal), (self.bank, None))
        rows = entry.transactions.all()
        self.assertEqual({row.goal for row in rows}, {self.holiday, self.car})
        self.assertEqual({row.kind for row in rows}, {Transaction.Kind.INTEREST})
        self.assertEqual({row.occurred_at for row in rows}, {entry.occurred_at})
        self.assertEqual(sum(row.amount_minor for row in rows), 400)

    def test_fee_writes_one_entry_and_one_transaction_per_charged_goal(self):
        entry = goals.apply_fee(self.saver, self.bank.pk, 400, next_minute(), message='bank fee')

        self.assertEqual(self.entries(Kind.FEE).get(), entry)
        self.assertEqual(entry.message, 'bank fee')
        self.assertEqual((entry.place, entry.goal), (self.bank, None))
        rows = entry.transactions.all()
        self.assertEqual({row.goal for row in rows}, {self.holiday, self.car})
        self.assertEqual({row.kind for row in rows}, {Transaction.Kind.FEE})
        self.assertEqual(sum(row.amount_minor for row in rows), -400)

    def test_a_rejected_interest_or_fee_writes_no_entry(self):
        before = Entry.objects.count()

        with self.assertRaises(goals.FeeRejected):
            goals.apply_fee(self.saver, self.bank.pk, 999_999, next_minute(), message='huge')
        with self.assertRaises(goals.InterestRejected):
            goals.apply_interest(self.saver, self.bank.pk, 0, next_minute(), message='none')

        self.assertEqual(Entry.objects.count(), before)

    def test_place_actions_write_entries_that_their_status_events_point_at(self):
        opened_at, retired_at, reactivated_at = next_minute(), next_minute(), next_minute()

        place = create_place(self.saver, 'Spare', opened_at, message='opened it')
        retire_place(self.saver, place.pk, retired_at, message='closing it')
        reactivate_place(self.saver, place.pk, reactivated_at, message='back again')

        expected = [
            (PlaceStatusEvent.Kind.OPENED, Kind.PLACE_OPENED, opened_at, 'opened it'),
            (PlaceStatusEvent.Kind.RETIRED, Kind.PLACE_RETIRED, retired_at, 'closing it'),
            (
                PlaceStatusEvent.Kind.REACTIVATED, Kind.PLACE_REACTIVATED, reactivated_at,
                'back again',
            ),
        ]
        events = list(PlaceStatusEvent.objects.filter(place=place).select_related('entry'))
        self.assertEqual(len(events), 3)
        for event, (event_kind, entry_kind, when, message) in zip(events, expected, strict=True):
            with self.subTest(kind=event_kind):
                self.assertEqual(event.kind, event_kind)
                self.assertEqual(event.entry.kind, entry_kind)
                self.assertEqual(event.entry.message, message)
                self.assertEqual(event.entry.occurred_at, when)
                self.assertEqual((event.entry.place, event.entry.goal), (place, None))
                self.assertEqual(self.entries(entry_kind, place=place).count(), 1)


class JournalOrderTests(TestCase):
    """Entry ids follow the recording order, whatever the kinds, within one minute."""

    def setUp(self):
        self.saver = User.objects.create_user(username='order-saver', password='unused')
        self.bank = make_place(self.saver, 'Bank')
        self.old_goal = create_goal(self.saver, 'Old', 500, place=self.bank)

    def _record(self, order, when):
        # Three unrelated scopes, so all of them may sit in the same minute.
        actions = {
            'goal': lambda: goals.create_goal(self.saver, f'Goal {when:%H%M}', when),
            'place': lambda: create_place(self.saver, f'Place {when:%H%M}', when),
            'deposit': lambda: goals.apply_movements(
                self.saver, {self.old_goal.pk: goals.Movement(self.bank.pk, 10)}, {}, when,
            ),
        }
        for name in order:
            actions[name]()

    def _kinds_at(self, when):
        return list(
            Entry.objects.filter(saver=self.saver, occurred_at=when).values_list('kind', flat=True),
        )

    def test_a_goal_then_a_place_then_a_deposit_in_one_minute_keep_that_order(self):
        when = next_minute()

        self._record(['goal', 'place', 'deposit'], when)

        self.assertEqual(
            self._kinds_at(when), [Kind.GOAL_OPENED, Kind.PLACE_OPENED, Kind.DEPOSIT],
        )

    def test_the_reverse_call_order_gives_the_reverse_entry_order(self):
        when = next_minute()

        self._record(['deposit', 'place', 'goal'], when)

        self.assertEqual(
            self._kinds_at(when), [Kind.DEPOSIT, Kind.PLACE_OPENED, Kind.GOAL_OPENED],
        )


class EntryConstraintTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='constraint-saver', password='unused')
        self.place = make_place(self.saver, 'Bank')
        self.goal = create_goal(self.saver, 'Holiday')

    def _create(self, kind, *, goal=None, place=None):
        return Entry.objects.create(
            saver=self.saver, kind=kind, occurred_at=next_minute(), goal=goal, place=place,
        )

    def test_each_kind_accepts_its_own_goal_and_place_combination(self):
        accepted = {
            Kind.DEPOSIT: (self.goal, self.place),
            Kind.WITHDRAWAL: (self.goal, self.place),
            Kind.INTEREST: (None, self.place),
            Kind.FEE: (None, self.place),
            Kind.GOAL_OPENED: (self.goal, None),
            Kind.GOAL_CLOSED: (self.goal, None),
            Kind.PLACE_OPENED: (None, self.place),
            Kind.PLACE_RETIRED: (None, self.place),
            Kind.PLACE_REACTIVATED: (None, self.place),
        }
        for kind, (goal, place) in accepted.items():
            with self.subTest(kind=kind):
                self._create(kind, goal=goal, place=place)

    def test_a_goal_or_place_that_does_not_match_the_kind_is_rejected(self):
        rejected = [
            (Kind.DEPOSIT, None, self.place),
            (Kind.DEPOSIT, self.goal, None),
            (Kind.WITHDRAWAL, None, None),
            (Kind.INTEREST, self.goal, self.place),
            (Kind.INTEREST, None, None),
            (Kind.FEE, self.goal, self.place),
            (Kind.GOAL_OPENED, None, None),
            (Kind.GOAL_OPENED, self.goal, self.place),
            (Kind.GOAL_CLOSED, None, self.place),
            (Kind.PLACE_OPENED, self.goal, self.place),
            (Kind.PLACE_RETIRED, None, None),
            (Kind.PLACE_REACTIVATED, self.goal, None),
        ]
        for kind, goal, place in rejected:
            with self.subTest(kind=kind, goal=goal, place=place):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    self._create(kind, goal=goal, place=place)


class MessageFieldTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='message-saver', password='unused')
        self.client.force_login(self.saver)

    def _goal_data(self, message, name='Holiday'):
        return {
            'name': name, 'message': message, **time_fields(next_minute(), field='created_at'),
        }

    def test_a_201_character_message_is_refused_on_the_goal_form(self):
        form = GoalForm(self._goal_data('a' * 201), saver=self.saver)

        self.assertFalse(form.is_valid())
        self.assertEqual(
            form.errors['message'],
            ['Ensure this value has at most 200 characters (it has 201).'],
        )

    def test_a_200_character_message_and_a_blank_one_are_accepted(self):
        for message in ('a' * 200, ''):
            with self.subTest(length=len(message)):
                self.assertTrue(GoalForm(self._goal_data(message), saver=self.saver).is_valid())

    def test_the_message_follows_the_time_on_the_movements_form(self):
        form = MovementsForm(goals=[], places=[])

        self.assertEqual(list(form.fields)[-2:], ['occurred_at', 'message'])

    def test_a_201_character_message_is_refused_over_http_and_nothing_is_recorded(self):
        response = self.client.post(reverse('goal_place_create'), self._goal_data('a' * 201))

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'Ensure this value has at most 200 characters (it has 201).',
            response.context['goal_form'].errors['message'],
        )
        self.assertFalse(Entry.objects.filter(saver=self.saver).exists())


class MessageViewTests(TestCase):
    """Each of the seven forms stores its message on the entry; the message stays optional."""

    def setUp(self):
        self.saver = User.objects.create_user(username='view-saver', password='unused')
        self.client.force_login(self.saver)
        self.bank = make_place(self.saver, 'Bank')
        self.goal = create_goal(self.saver, 'Holiday', 1000, place=self.bank)

    def _entry(self, kind):
        return Entry.objects.filter(saver=self.saver, kind=kind).latest('id')

    def test_the_goal_form_stores_the_message(self):
        response = self.client.post(reverse('goal_place_create'), {
            'name': 'Car', 'message': 'for the car', **time_fields(next_minute(), 'created_at'),
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._entry(Kind.GOAL_OPENED).message, 'for the car')

    def test_the_place_form_stores_the_message(self):
        response = self.client.post(reverse('goal_place_create'), {
            'place-name': 'Cash', 'place-message': 'the wallet', 'add_place': '1',
            **time_fields(next_minute(), 'place-occurred_at'),
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._entry(Kind.PLACE_OPENED).message, 'the wallet')

    def test_the_movements_form_stores_the_message_and_it_is_optional(self):
        for action, kind, message in (
            ('deposit', Kind.DEPOSIT, 'top up'), ('withdrawal', Kind.WITHDRAWAL, ''),
        ):
            with self.subTest(action=action):
                response = self.client.post(reverse('movements'), {
                    'goal': self.goal.pk, 'action': action, 'place': self.bank.pk,
                    'amount': '1.00', 'message': message,
                    **time_fields(next_minute()),
                })

                self.assertEqual(response.status_code, 302)
                self.assertEqual(self._entry(kind).message, message)

    def test_the_interest_and_fee_form_stores_the_message(self):
        for entry_type, kind in (('interest', Kind.INTEREST), ('fee', Kind.FEE)):
            with self.subTest(entry_type=entry_type):
                response = self.client.post(reverse('entries'), {
                    'entry_type': entry_type, 'place': self.bank.pk, 'amount': '1.00',
                    'message': f'{entry_type} note', **time_fields(next_minute()),
                })

                self.assertEqual(response.status_code, 302)
                self.assertEqual(self._entry(kind).message, f'{entry_type} note')

    def test_the_close_form_stores_the_message(self):
        empty = create_goal(self.saver, 'Empty', 0)

        response = self.client.post(reverse('goal_close', args=[empty.pk]), {
            'message': 'finished', **time_fields(next_minute()),
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._entry(Kind.GOAL_CLOSED).message, 'finished')

    def test_the_retire_and_reactivate_forms_store_the_message(self):
        place = make_place(self.saver, 'Spare')

        retire = self.client.post(reverse('place_retire', args=[place.pk]), {
            'message': 'not needed', **time_fields(next_minute()),
        })
        reactivate = self.client.post(reverse('place_reactivate', args=[place.pk]), {
            'message': 'needed again', **time_fields(next_minute()),
        })

        self.assertEqual((retire.status_code, reactivate.status_code), (302, 302))
        self.assertEqual(self._entry(Kind.PLACE_RETIRED).message, 'not needed')
        self.assertEqual(self._entry(Kind.PLACE_REACTIVATED).message, 'needed again')

    def test_every_form_page_shows_a_message_box(self):
        empty = create_goal(self.saver, 'Empty', 0)
        spare = make_place(self.saver, 'Spare')
        retired = make_place(self.saver, 'Retired')
        retire_place(self.saver, retired.pk, next_minute())
        pages = [
            (reverse('goal_place_create'), 2),
            (reverse('money_change'), 2),
            (reverse('goal_close', args=[empty.pk]), 1),
            (reverse('place_retire', args=[spare.pk]), 1),
            (reverse('place_reactivate', args=[retired.pk]), 1),
        ]
        for url, expected in pages:
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertContains(response, 'Message:', count=expected)


class DeleteSaverAccountJournalTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='doomed-journal', password='unused')
        self.other = User.objects.create_user(username='kept-journal', password='unused')

    def test_account_deletion_removes_the_saver_entries_and_keeps_other_savers(self):
        bank = make_place(self.saver, 'Bank')
        goal = create_goal(self.saver, 'Holiday', 1000, place=bank)
        goals.apply_interest(self.saver, bank.pk, 100, next_minute(), message='interest')
        retired = make_place(self.saver, 'Old')
        retire_place(self.saver, retired.pk, next_minute(), message='retired')
        goals.apply_movements(
            self.saver, {}, {goal.pk: goals.Movement(bank.pk, 1100)}, next_minute(),
        )
        goals.close_goal(self.saver, goal.pk, next_minute(), message='closed')
        kept_bank = make_place(self.other, 'Bank')
        create_goal(self.other, 'Kept', 700, place=kept_bank)
        kept_entries = Entry.objects.filter(saver=self.other).count()
        self.assertGreater(Entry.objects.filter(saver=self.saver).count(), 5)

        delete_saver_account(self.saver)

        self.assertFalse(Entry.objects.filter(saver_id=self.saver.pk).exists())
        self.assertFalse(User.objects.filter(pk=self.saver.pk).exists())
        self.assertEqual(Entry.objects.filter(saver=self.other).count(), kept_entries)
        self.assertEqual(PlaceStatusEvent.objects.filter(entry__saver=self.other).count(), 1)

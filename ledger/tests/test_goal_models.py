from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from ledger.goals import goals_with_balances
from ledger.models import Entry, Goal, Transaction
from ledger.tests.support import FIXTURE_OPENED_AT, default_place, make_entry, next_minute

User = get_user_model()


class GoalModelTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='model-saver', password='unused')
        self.other = User.objects.create_user(username='model-other', password='unused')

    def test_same_name_for_one_saver_is_rejected(self):
        Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)

    def test_same_name_for_different_savers_is_allowed(self):
        Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)
        Goal.objects.create(saver=self.other, name='Holiday', created_at=FIXTURE_OPENED_AT)

        self.assertEqual(Goal.objects.filter(name='Holiday').count(), 2)

    def test_deposit_with_zero_or_negative_amount_is_rejected(self):
        goal = Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)

        for amount in (0, -1):
            with self.subTest(amount=amount):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    make_entry(
                        goal=goal, kind=Transaction.Kind.DEPOSIT, amount_minor=amount,
                    )

    def test_an_entry_needs_a_place_and_a_time(self):
        goal = Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)

        place = default_place(self.saver)
        entry = Entry.objects.create(
            saver=self.saver, kind=Entry.Kind.DEPOSIT, occurred_at=next_minute(),
            goal=goal, place=place,
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            Transaction.objects.create(
                entry=entry, goal=goal, kind=Transaction.Kind.DEPOSIT, amount_minor=1,
                occurred_at=timezone.now(),
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Transaction.objects.create(
                entry=entry, goal=goal, kind=Transaction.Kind.DEPOSIT, amount_minor=1,
                place=place,
            )

    def test_deposit_with_positive_amount_is_allowed(self):
        goal = Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)

        make_entry(goal=goal, kind=Transaction.Kind.DEPOSIT, amount_minor=1)

        self.assertEqual(goal.transactions.count(), 1)

    def test_withdrawal_with_negative_amount_is_allowed(self):
        goal = Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)

        make_entry(
            goal=goal, kind=Transaction.Kind.WITHDRAWAL, amount_minor=-1,
        )

        self.assertEqual(goal.transactions.count(), 1)

    def test_withdrawal_with_zero_or_positive_amount_is_rejected(self):
        goal = Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)

        for amount in (0, 1):
            with self.subTest(amount=amount):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    make_entry(
                        goal=goal, kind=Transaction.Kind.WITHDRAWAL, amount_minor=amount,
                    )

    def test_deposit_with_negative_amount_is_rejected_by_sign_rule(self):
        goal = Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_entry(
                goal=goal, kind=Transaction.Kind.DEPOSIT, amount_minor=-100,
            )

    def test_goal_balance_is_the_signed_sum_of_deposits_and_withdrawals(self):
        goal = Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)
        make_entry(goal=goal, kind=Transaction.Kind.DEPOSIT, amount_minor=1000)
        make_entry(goal=goal, kind=Transaction.Kind.WITHDRAWAL, amount_minor=-250)
        make_entry(goal=goal, kind=Transaction.Kind.DEPOSIT, amount_minor=50)

        balance = goals_with_balances(self.saver)[0].balance_minor

        self.assertEqual(balance, 800)

    def test_deleting_a_saver_with_a_goal_is_protected(self):
        Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)

        with self.assertRaises(ProtectedError):
            self.saver.delete()

        self.assertTrue(Goal.objects.filter(saver=self.saver).exists())

    def test_deleting_a_goal_with_transactions_is_protected(self):
        goal = Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)
        make_entry(goal=goal, kind=Transaction.Kind.DEPOSIT, amount_minor=100)

        with self.assertRaises(ProtectedError):
            goal.delete()

        self.assertEqual(goal.transactions.count(), 1)

    def test_interest_with_positive_amount_is_allowed(self):
        goal = Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)

        make_entry(goal=goal, kind=Transaction.Kind.INTEREST, amount_minor=1)

        self.assertEqual(goal.transactions.count(), 1)

    def test_interest_with_zero_or_negative_amount_is_rejected(self):
        goal = Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)

        for amount in (0, -1):
            with self.subTest(amount=amount):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    make_entry(
                        goal=goal, kind=Transaction.Kind.INTEREST, amount_minor=amount,
                    )

    def test_rows_of_one_interest_entry_share_one_entry(self):
        first_goal = Goal.objects.create(
            saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT,
        )
        second_goal = Goal.objects.create(
            saver=self.saver, name='Car', created_at=FIXTURE_OPENED_AT,
        )
        entry = Entry.objects.create(
            saver=self.saver, kind=Entry.Kind.INTEREST, occurred_at=next_minute(),
            place=default_place(self.saver),
        )

        for goal, amount in ((first_goal, 60), (second_goal, 40)):
            make_entry(
                goal=goal, kind=Transaction.Kind.INTEREST, amount_minor=amount, entry=entry,
            )

        self.assertEqual(
            set(entry.transactions.values_list('goal_id', flat=True)),
            {first_goal.id, second_goal.id},
        )
        self.assertIsNone(entry.goal)

    def test_each_deposit_and_withdrawal_has_its_own_entry_of_its_kind(self):
        goal = Goal.objects.create(saver=self.saver, name='Holiday', created_at=FIXTURE_OPENED_AT)
        make_entry(goal=goal, kind=Transaction.Kind.DEPOSIT, amount_minor=100)
        make_entry(goal=goal, kind=Transaction.Kind.WITHDRAWAL, amount_minor=-10)

        entries = [row.entry for row in goal.transactions.select_related('entry').order_by('pk')]

        self.assertEqual(
            [entry.kind for entry in entries], [Entry.Kind.DEPOSIT, Entry.Kind.WITHDRAWAL],
        )
        self.assertEqual(len({entry.pk for entry in entries}), 2)
        self.assertEqual([entry.goal for entry in entries], [goal, goal])

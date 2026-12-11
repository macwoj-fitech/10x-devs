from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings
from django.utils import timezone

from ledger.accounts import delete_saver_account
from ledger.admin_identity import sync_admin_account
from ledger.models import Goal, Place, PlaceStatusEvent, Transaction
from ledger.places import create_place, retire_place
from ledger.tests.support import apply_movements, create_goal, make_entry, make_place
from ledger.tests.test_admin_identity import TEST_PASSWORD, TEST_USERNAME

User = get_user_model()

SAVER_USERNAME = 'doomed-saver'
OTHER_SAVER_USERNAME = 'other-saver'


@override_settings(
    ADMIN_USERNAME=TEST_USERNAME,
    ADMIN_PASSWORD=TEST_PASSWORD,
    SECURE_SSL_REDIRECT=False,
)
class DeleteSaverAccountTests(TestCase):
    def setUp(self):
        User.objects.all().delete()
        sync_admin_account('default')
        self.admin_user = User.objects.get(username=TEST_USERNAME)
        self.saver = User.objects.create_user(username=SAVER_USERNAME, password='x')
        self.other_saver = User.objects.create_user(username=OTHER_SAVER_USERNAME, password='x')

    def test_removes_saver_with_non_zero_and_zero_balance_goals_and_all_transactions(self):
        funded = create_goal(self.saver, 'Funded', 5000)
        cleared = create_goal(self.saver, 'Cleared', 700)
        apply_movements(self.saver, deposits={}, withdrawals={cleared.pk: 700})
        goal_ids = [funded.pk, cleared.pk]
        transaction_count = Transaction.objects.filter(goal_id__in=goal_ids).count()

        goals_removed, transactions_removed = delete_saver_account(self.saver)

        self.assertEqual((goals_removed, transactions_removed), (2, transaction_count))
        self.assertFalse(User.objects.filter(pk=self.saver.pk).exists())
        self.assertFalse(Goal.objects.filter(pk__in=goal_ids).exists())
        self.assertFalse(Transaction.objects.filter(goal_id__in=goal_ids).exists())

    def test_removes_saver_with_no_goals(self):
        goals_removed, transactions_removed = delete_saver_account(self.saver)

        self.assertEqual((goals_removed, transactions_removed), (0, 0))
        self.assertFalse(User.objects.filter(pk=self.saver.pk).exists())

    def test_leaves_other_savers_goals_and_transactions_untouched(self):
        create_goal(self.saver, 'Doomed', 1000)
        kept = create_goal(self.other_saver, 'Kept', 2500)
        kept_transactions = list(Transaction.objects.filter(goal=kept).values_list('pk', flat=True))

        delete_saver_account(self.saver)

        self.assertTrue(User.objects.filter(pk=self.other_saver.pk).exists())
        self.assertTrue(Goal.objects.filter(pk=kept.pk).exists())
        self.assertEqual(
            list(Transaction.objects.filter(goal=kept).values_list('pk', flat=True)),
            kept_transactions,
        )

    def test_removes_saver_places_including_ones_that_held_money(self):
        place = make_place(self.saver, 'Bank')
        kept = make_place(self.other_saver, 'Bank')
        goal = create_goal(self.saver, 'Funded', 0)
        make_entry(
            goal=goal, place=place, kind=Transaction.Kind.DEPOSIT, amount_minor=500,
        )

        delete_saver_account(self.saver)

        self.assertFalse(Place.objects.filter(pk=place.pk).exists())
        self.assertTrue(Place.objects.filter(pk=kept.pk).exists())

    def test_removes_the_status_events_of_the_saver_places_and_keeps_other_savers(self):
        now = timezone.now()
        place = create_place(self.saver, 'Bank', occurred_at=now - timedelta(days=3))
        retire_place(self.saver, place.pk, occurred_at=now - timedelta(days=1))
        kept = create_place(self.other_saver, 'Bank', occurred_at=now - timedelta(days=3))

        delete_saver_account(self.saver)

        self.assertFalse(PlaceStatusEvent.objects.filter(place_id=place.pk).exists())
        self.assertEqual(PlaceStatusEvent.objects.filter(place=kept).count(), 1)

    def test_refuses_protected_admin_and_rolls_back_its_goal_deletion(self):
        admin_goal = create_goal(self.admin_user, 'Admin goal', 300)

        with self.assertRaises(PermissionDenied):
            delete_saver_account(self.admin_user)

        self.assertTrue(User.objects.filter(pk=self.admin_user.pk).exists())
        self.assertTrue(Goal.objects.filter(pk=admin_goal.pk).exists())
        self.assertEqual(Transaction.objects.filter(goal=admin_goal).count(), 1)

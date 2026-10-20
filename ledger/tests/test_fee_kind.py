from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from ledger.models import Goal, Transaction

User = get_user_model()


class FeeKindTests(TestCase):
    def setUp(self):
        self.saver = User.objects.create_user(username='fee-saver', password='unused')
        self.goal = Goal.objects.create(saver=self.saver, name='Fee goal')

    def test_fee_is_a_transaction_kind_with_the_fee_value(self):
        self.assertEqual(Transaction.Kind.FEE, 'fee')

    def test_fee_row_with_a_negative_amount_is_accepted(self):
        Transaction.objects.create(goal=self.goal, kind=Transaction.Kind.FEE, amount_minor=-250)

        self.assertTrue(
            Transaction.objects.filter(goal=self.goal, kind='fee', amount_minor=-250).exists(),
        )

    def test_fee_row_with_a_positive_amount_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Transaction.objects.create(goal=self.goal, kind='fee', amount_minor=250)

    def test_existing_kinds_keep_their_sign_rules(self):
        rejected = [
            ('deposit', -100),
            ('withdrawal', 100),
            ('interest', -100),
        ]
        for kind, amount in rejected:
            with self.subTest(kind=kind, amount=amount), self.assertRaises(IntegrityError), \
                    transaction.atomic():
                Transaction.objects.create(goal=self.goal, kind=kind, amount_minor=amount)

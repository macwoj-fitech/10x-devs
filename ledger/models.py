from django.conf import settings
from django.db import models
from django.db.models import Q


class Goal(models.Model):
    saver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='goals',
    )
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['saver', 'name'], name='unique_goal_name_per_saver'),
        ]


class Transaction(models.Model):
    class Kind(models.TextChoices):
        DEPOSIT = 'deposit', 'Deposit'

    goal = models.ForeignKey(
        Goal,
        on_delete=models.PROTECT,
        related_name='transactions',
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    # Signed: later withdrawals are negative. This slice writes only positive deposits.
    amount_minor = models.BigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(kind='deposit') | Q(amount_minor__gt=0),
                name='deposit_amount_positive',
            ),
        ]

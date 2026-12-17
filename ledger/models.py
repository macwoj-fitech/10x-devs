from django.conf import settings
from django.db import models
from django.db.models import Q


class Goal(models.Model):
    saver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='goals',
    )
    # Wider than the form's 100 so a closed goal's "(closed on <date>)" suffix always fits.
    name = models.CharField(max_length=150)
    # The saver-entered creation time; it bounds the goal's entries and its closing.
    created_at = models.DateTimeField()
    # Server-set by close_goal; NULL means the goal is active.
    closed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['saver', 'name'], name='unique_goal_name_per_saver'),
        ]


class Place(models.Model):
    saver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='places',
    )
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
    # Server-set by retire_place; NULL means the place is active. While retired, mirrors the time
    # of the latest retired status event.
    retired_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['saver', 'name'], name='unique_place_name_per_saver'),
        ]


class Entry(models.Model):
    """One saver action, as a header row. The ordered, message-carrying journal. Not in the admin.

    Transaction rows (money) and PlaceStatusEvent rows (place status) point at their Entry. Rows
    are created while the saver row is locked, so `id` gives the recording order. Read the journal
    as (occurred_at, id).
    """

    class Kind(models.TextChoices):
        DEPOSIT = 'deposit', 'Deposit'
        WITHDRAWAL = 'withdrawal', 'Withdrawal'
        INTEREST = 'interest', 'Interest'
        FEE = 'fee', 'Fee'
        GOAL_OPENED = 'goal_opened', 'Goal opened'
        GOAL_CLOSED = 'goal_closed', 'Goal closed'
        PLACE_OPENED = 'place_opened', 'Place opened'
        PLACE_RETIRED = 'place_retired', 'Place retired'
        PLACE_REACTIVATED = 'place_reactivated', 'Place reactivated'

    saver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='entries',
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    # Saver-entered time (Polish local time in the form, stored as UTC), to the minute.
    occurred_at = models.DateTimeField()
    message = models.CharField(max_length=200, blank=True)
    # Which of goal and place is set depends on the kind (see the constraint below).
    goal = models.ForeignKey(
        Goal,
        on_delete=models.PROTECT,
        related_name='entries',
        null=True,
        blank=True,
    )
    place = models.ForeignKey(
        Place,
        on_delete=models.PROTECT,
        related_name='entries',
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['occurred_at', 'id']
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        kind__in=('deposit', 'withdrawal'),
                        goal__isnull=False, place__isnull=False,
                    )
                    | Q(kind__in=('interest', 'fee'), goal__isnull=True, place__isnull=False)
                    | Q(
                        kind__in=('goal_opened', 'goal_closed'),
                        goal__isnull=False, place__isnull=True,
                    )
                    | Q(
                        kind__in=('place_opened', 'place_retired', 'place_reactivated'),
                        goal__isnull=True, place__isnull=False,
                    )
                ),
                name='entry_goal_and_place_match_kind',
            ),
        ]


class PlaceStatusEvent(models.Model):
    """Append-only log of a place's opened, retired and reactivated times. Not in the admin."""

    class Kind(models.TextChoices):
        OPENED = 'opened', 'Opened'
        RETIRED = 'retired', 'Retired'
        REACTIVATED = 'reactivated', 'Reactivated'

    entry = models.OneToOneField(
        Entry,
        on_delete=models.PROTECT,
        related_name='status_event',
        editable=False,
    )
    place = models.ForeignKey(
        Place,
        on_delete=models.PROTECT,
        related_name='status_events',
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    # Saver-entered time (Polish local time in the form, stored as UTC), to the
    # minute. Each event must be strictly later than the place's previous event.
    occurred_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['occurred_at', 'id']


class Transaction(models.Model):
    class Kind(models.TextChoices):
        DEPOSIT = 'deposit', 'Deposit'
        WITHDRAWAL = 'withdrawal', 'Withdrawal'
        INTEREST = 'interest', 'Interest'
        FEE = 'fee', 'Fee'

    goal = models.ForeignKey(
        Goal,
        on_delete=models.PROTECT,
        related_name='transactions',
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    # Signed: deposits and interest are positive, withdrawals are negative.
    amount_minor = models.BigIntegerField()
    # The journal entry this row belongs to. An interest or fee entry has one row per receiving
    # goal; a deposit or withdrawal has exactly one. `kind` and `occurred_at` below are copies of
    # the entry's, so balance and history reads need no join.
    entry = models.ForeignKey(
        Entry,
        on_delete=models.PROTECT,
        related_name='transactions',
        editable=False,
    )
    place = models.ForeignKey(
        Place,
        on_delete=models.PROTECT,
        related_name='transactions',
        editable=False,
    )
    # Saver-entered time (Polish local time in the form, stored as UTC), to the
    # minute. Back-dating is bounded per goal and place (see goals.checked_entry_time).
    occurred_at = models.DateTimeField(editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(kind='deposit', amount_minor__gt=0)
                    | Q(kind='withdrawal', amount_minor__lt=0)
                    | Q(kind='interest', amount_minor__gt=0)
                    | Q(kind='fee', amount_minor__lt=0)
                ),
                name='amount_sign_matches_kind',
            ),
        ]

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction

from ledger.models import Entry, Goal, Place, PlaceStatusEvent, Transaction


def delete_saver_account(user: AbstractBaseUser) -> tuple[int, int]:
    with transaction.atomic():
        # Lock the saver row before the goals, as every entry writer does (see checked_entry_time).
        get_user_model().objects.select_for_update().get(pk=user.pk)
        goals = list(Goal.objects.select_for_update().filter(saver=user).order_by('pk'))
        goal_pks = [goal.pk for goal in goals]
        # Transaction.entry, Transaction.goal, PlaceStatusEvent.entry, PlaceStatusEvent.place,
        # Entry.goal, Entry.place, Entry.saver, Goal.saver and Place.saver are PROTECT, so each
        # level goes before its parent: the detail rows, then the entries, then goals and places.
        _, per_model = Transaction.objects.filter(goal_id__in=goal_pks).delete()
        PlaceStatusEvent.objects.filter(place__saver=user).delete()
        Entry.objects.filter(saver=user).delete()
        Goal.objects.filter(pk__in=goal_pks).delete()
        Place.objects.filter(saver=user).delete()
        # The pre_delete guard refuses the protected admin here, which rolls back the block above.
        user.delete()
    return len(goal_pks), per_model.get(Transaction._meta.label, 0)

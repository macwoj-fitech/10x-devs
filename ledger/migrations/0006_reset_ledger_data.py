from django.conf import settings
from django.db import migrations


def reset_ledger_data(apps, schema_editor):
    # Historical models bypass the pre_delete guard, so the privileged-row filter below is the
    # only protection for the configured admin; is_staff/is_superuser is the invariant it relies on.
    Transaction = apps.get_model('ledger', 'Transaction')
    Goal = apps.get_model('ledger', 'Goal')
    User = apps.get_model(settings.AUTH_USER_MODEL)
    Transaction.objects.all().delete()
    Goal.objects.all().delete()
    User.objects.filter(is_staff=False, is_superuser=False).delete()


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('ledger', '0005_goal_closed_at'),
    ]

    operations = [
        migrations.RunPython(reset_ledger_data, migrations.RunPython.noop),
    ]

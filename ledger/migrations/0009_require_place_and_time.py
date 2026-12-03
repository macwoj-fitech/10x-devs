import django.db.models.deletion
from django.db import migrations, models
from django.db.models import F


def backfill_missing_times(apps, schema_editor):
    # Withdrawals recorded before they took a time. The server's own stamp is the honest value;
    # production holds no such rows (0006 reset it), so this only repairs local databases.
    Transaction = apps.get_model('ledger', 'Transaction')
    Transaction.objects.filter(occurred_at__isnull=True).update(occurred_at=F('created_at'))


class Migration(migrations.Migration):

    dependencies = [
        ('ledger', '0008_delete_unplaced_entries'),
    ]

    operations = [
        migrations.RunPython(backfill_missing_times, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='transaction',
            name='place',
            field=models.ForeignKey(
                editable=False,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='transactions',
                to='ledger.place',
            ),
        ),
        migrations.AlterField(
            model_name='transaction',
            name='occurred_at',
            field=models.DateTimeField(editable=False),
        ),
    ]

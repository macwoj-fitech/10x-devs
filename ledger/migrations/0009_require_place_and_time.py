import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ledger', '0008_delete_unplaced_entries'),
    ]

    operations = [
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

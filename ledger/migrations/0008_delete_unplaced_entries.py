from django.db import migrations


def delete_unplaced_entries(apps, schema_editor):
    # Entries written before places existed. Production already lost them in 0006; this only
    # clears local databases so 0009 can make place required.
    Transaction = apps.get_model('ledger', 'Transaction')
    Transaction.objects.filter(place__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('ledger', '0007_places'),
    ]

    operations = [
        migrations.RunPython(delete_unplaced_entries, migrations.RunPython.noop),
    ]

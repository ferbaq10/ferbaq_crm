import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0004_seed_status_por_cerrar'),
        ('opportunity', '0011_historicalopportunity_order_closing_date_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='historicalopportunity',
            name='work_cell',
            field=models.ForeignKey(blank=True, db_constraint=False, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='catalog.workcell', verbose_name='Célula de trabajo'),
        ),
        migrations.AddField(
            model_name='opportunity',
            name='work_cell',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='opportunities', to='catalog.workcell', verbose_name='Célula de trabajo'),
        ),
    ]

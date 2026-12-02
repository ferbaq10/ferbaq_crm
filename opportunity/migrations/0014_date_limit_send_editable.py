from django.db import migrations, models


class Migration(migrations.Migration):
    """La fecha límite de envío dejaba de ser editable porque se rellenaba sola con la
    fecha de creación (auto_now_add). Solo cambia la definición del campo: no modifica
    ningún dato existente."""

    dependencies = [
        ('opportunity', '0013_backfill_opportunity_work_cell'),
    ]

    operations = [
        migrations.AlterField(
            model_name='historicalopportunity',
            name='date_limit_send',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Fecha límite de envío'),
        ),
        migrations.AlterField(
            model_name='opportunity',
            name='date_limit_send',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Fecha límite de envío'),
        ),
    ]

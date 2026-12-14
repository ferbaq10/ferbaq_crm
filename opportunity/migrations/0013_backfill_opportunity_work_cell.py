from django.db import migrations
from django.db.models import OuterRef, Subquery


def copiar_celula_del_proyecto(apps, schema_editor):
    """Cada oportunidad existente queda con la célula de su proyecto (lo mismo
    que ya se usaba de forma implícita). Solo toca filas sin célula, es
    idempotente y no genera historial."""
    Opportunity = apps.get_model('opportunity', 'Opportunity')
    Project = apps.get_model('project', 'Project')
    Opportunity.objects.filter(work_cell__isnull=True).update(
        work_cell_id=Subquery(
            Project.objects.filter(pk=OuterRef('project_id')).values('work_cell_id')[:1]
        )
    )


class Migration(migrations.Migration):

    dependencies = [
        ('opportunity', '0012_opportunity_work_cell'),
        ('project', '0003_project_shared_work_cells'),
    ]

    operations = [
        migrations.RunPython(copiar_celula_del_proyecto, migrations.RunPython.noop),
    ]

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0004_seed_status_por_cerrar'),
        ('project', '0002_create_roles_permissions_project'),
    ]

    operations = [
        migrations.AddField(
            model_name='project',
            name='shared_work_cells',
            field=models.ManyToManyField(blank=True, related_name='shared_projects', to='catalog.workcell', verbose_name='Células con acceso'),
        ),
    ]

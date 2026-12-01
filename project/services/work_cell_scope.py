"""
Alcance por célula de trabajo cuando un proyecto lo pueden usar varias células.

Reglas:
- Un proyecto es accesible para quien pertenezca a su célula dueña (`work_cell`)
  o a alguna de sus células adicionales (`shared_work_cells`).
- Una oportunidad pertenece a su propia célula (`work_cell`); si viene vacía
  (datos viejos) se usa la célula dueña del proyecto.
- Los clientes, contactos y actividades se ven si están ligados a un proyecto
  accesible.

Todo se resuelve con subconsultas (`IN`) y no con uniones, para que un filtro
nunca duplique filas.
"""
from django.db.models import Q
from rest_framework.exceptions import ValidationError

from catalog.models import WorkCellUser
from project.models import Project
from users.models import RoleScope
from users.services.access import resolve_scope

MENSAJE_PROYECTO_NO_PERMITIDO = (
    'No tienes acceso a este proyecto: ninguna de tus células de trabajo '
    'está autorizada para usarlo.'
)


def user_cell_ids(user):
    return WorkCellUser.objects.filter(user=user).values('work_cell_id')


def accessible_project_ids(user):
    cells = user_cell_ids(user)
    shared = Project.shared_work_cells.through.objects.filter(
        workcell_id__in=cells
    ).values('project_id')
    return Project.objects.filter(
        Q(work_cell_id__in=cells) | Q(pk__in=shared)
    ).values('pk')


def project_access_q(user) -> Q:
    return Q(pk__in=accessible_project_ids(user))


def client_access_q(user) -> Q:
    from client.models import Client
    return Q(pk__in=Client.projects.through.objects.filter(
        project_id__in=accessible_project_ids(user)
    ).values('client_id'))


def contact_access_q(user) -> Q:
    from client.models import Client
    from contact.models import Contact
    client_ids = Client.projects.through.objects.filter(
        project_id__in=accessible_project_ids(user)
    ).values('client_id')
    return Q(pk__in=Contact.clients.through.objects.filter(
        client_id__in=client_ids
    ).values('contact_id'))


def project_fk_access_q(user, field: str = 'project') -> Q:
    """Para modelos con FK a proyecto (p. ej. la bitácora de actividades)."""
    return Q(**{f'{field}_id__in': accessible_project_ids(user)})


def opportunity_access_q(user) -> Q:
    cells = user_cell_ids(user)
    return (
        Q(work_cell_id__in=cells)
        | Q(work_cell__isnull=True, project__work_cell_id__in=cells)
    )


def effective_work_cell(opportunity):
    """Célula de la oportunidad (la propia; si no tiene, la del proyecto)."""
    return opportunity.work_cell or getattr(opportunity.project, 'work_cell', None)


def user_in_opportunity_cell(user, opportunity) -> bool:
    cell = effective_work_cell(opportunity)
    return bool(cell and cell.users.filter(id=user.id).exists())


def resolve_work_cell(user, project):
    """
    Célula con la que `user` crea una oportunidad en `project`.

    - Si el usuario pertenece a la célula dueña, se usa esa (como siempre).
    - Si no, la primera célula adicional del proyecto a la que pertenezca.
    - Los usuarios con alcance total (o superusuarios) que no pertenecen a
      ninguna usan la célula dueña.
    - Para cualquier otro caso se rechaza con un mensaje claro.
    """
    if project is None:
        return None
    owner = project.work_cell
    user_cells = set(
        WorkCellUser.objects.filter(user=user).values_list('work_cell_id', flat=True)
    )
    if owner is not None and owner.pk in user_cells:
        return owner
    shared = project.shared_work_cells.filter(pk__in=user_cells).order_by('pk').first()
    if shared is not None:
        return shared
    if user.is_superuser or resolve_scope(user) == RoleScope.ALL:
        return owner
    raise ValidationError({'project': [MENSAJE_PROYECTO_NO_PERMITIDO]})

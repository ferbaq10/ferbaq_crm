from typing import TypeVar
from django.contrib.auth.models import User
from django.db.models import QuerySet

from users.models import RoleScope
from users.services.access import resolve_scope

T = TypeVar('T')


class BaseService:
    def add_filter_by_rol(self,
                          user: User,
                          queryset: QuerySet[T],
                          workcell_filter_field: str = "project__work_cell__users",
                          owner_field: str = 'users',
                          workcell_q=None,
                          owner_q=None) -> QuerySet[T]:
        """
        Args:
            workcell_filter_field: Campo para filtrar por work_cell (ej: "project__work_cell__users")
            :param owner_field:  Campo para filtrar por agent by default, but use params for changes
            :param workcell_q: opcional, función `usuario -> Q` que reemplaza a workcell_filter_field
                               (se usa cuando un proyecto puede ser de varias células)
            :param owner_q: opcional, función `usuario -> Q` que reemplaza a owner_field
        """
        scope = resolve_scope(user)

        if scope == RoleScope.ALL:
            return queryset
        elif scope == RoleScope.WORKCELL:
            if workcell_q is not None:
                return queryset.filter(workcell_q(user))
            filter_kwargs = {workcell_filter_field: user}
            return queryset.filter(**filter_kwargs)
        elif scope == RoleScope.OWNED:
            if owner_q is not None:
                return queryset.filter(owner_q(user))
            filter_owner_kwargs = {owner_field: user}
            return queryset.filter(**filter_owner_kwargs)
        else:
            return queryset.none()
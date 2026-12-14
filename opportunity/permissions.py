from rest_framework.permissions import BasePermission
from users.models import RoleScope
from users.services.access import resolve_scope
from project.services.work_cell_scope import user_in_opportunity_cell

class CanAccessOpportunity(BasePermission):
    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_superuser:
            return True

        scope = resolve_scope(user)
        if scope == RoleScope.ALL:
            return True
        if scope == RoleScope.OWNED:
            return obj.agent_id == user.id
        if scope == RoleScope.WORKCELL:
            # evita consultas N+1 si no tienes prefetched: usa IDs
            return user_in_opportunity_cell(user, obj)
        return False

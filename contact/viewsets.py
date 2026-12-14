from django.utils.functional import cached_property
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from catalog.viewsets.base import CachedViewSet
from core.di import injector
from .filters import ContactFilter
from .models import Contact
from .serializers import ContactSerializer, ContactSimplifySerializer, ContactWriteSerializer
from .services.contact_service import ContactService

class ContactViewSet(CachedViewSet):
    model = Contact
    serializer_class = ContactSerializer
    filter_backends = [DjangoFilterBackend]  # Agregar filtros
    filterset_class = ContactFilter

    # Configuración específica de Contact
    cache_prefix = "contact"  # Override del "catalog" por defecto

    # Configuración para invalidaciones automáticas
    write_serializer_class = ContactWriteSerializer  # Para invalidaciones automáticas
    read_serializer_class = ContactSerializer  # Para respuestas optimizadas

    @cached_property
    def contact_service(self) -> ContactService:
        return injector.get(ContactService)

    def get_queryset(self):
        user = self.request.user
        return self.contact_service.get_base_queryset(user).distinct()

    def _quiere_lista_simple(self):
        """?simple=1 pide solo id/nombre/correo/teléfono (sin clientes ni proyectos anidados)."""
        return self.request.query_params.get('simple') in ('1', 'true', 'True')

    def get_serializer_class(self):
        if self.action == 'actives' and self._quiere_lista_simple():
            return ContactSimplifySerializer  # lista ligera para los menús desplegables
        if self.action in ['list', 'retrieve']:  # Para GET (lista o detalle)
            return ContactSerializer
        return ContactWriteSerializer  # Para POST, PUT, PATCH, DELETE

    def get_actives_queryset(self, request):
        user = request.user
        queryset = self.contact_service.get_base_queryset(user).filter(is_removed=False).distinct()

        filterset = ContactFilter(request.query_params, queryset=queryset)
        if not filterset.is_valid():
            raise ValidationError(filterset.errors)

        queryset = filterset.qs

        if self._quiere_lista_simple():
            # Sin los prefetch de clientes/proyectos que la lista ligera no usa.
            queryset = queryset.prefetch_related(None).select_related(None).order_by('name')

        return queryset


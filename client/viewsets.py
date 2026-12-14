import logging

from django.db import transaction
from django.utils.functional import cached_property
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from catalog.viewsets.base import CachedViewSet
from client.filters import ClientFilter
from client.models import Client
from client.serializers import ClientSerializer, ClientSimplifySerializer, ClientWriteSerializer
from client.services.client_service import ClientService
from core.di import injector

logger = logging.getLogger(__name__)


class ClientViewSet(CachedViewSet):
    model = Client
    serializer_class = ClientSerializer

    filter_backends = [DjangoFilterBackend]  # Agregar filtros
    filterset_class = ClientFilter

    @cached_property
    def client_service(self) -> ClientService:
        return injector.get(ClientService)


    def _quiere_lista_simple(self):
        """?simple=1 pide solo id/RFC/empresa (sin ciudad, grupo ni proyectos anidados)."""
        return self.request.query_params.get('simple') in ('1', 'true', 'True')

    def get_serializer_class(self):
        """Usar serializer correcto según la acción"""
        if self.action == 'actives' and self._quiere_lista_simple():
            return ClientSimplifySerializer  # lista ligera para los menús desplegables
        if self.action in ['list', 'retrieve']:
            return ClientSerializer
        return ClientWriteSerializer

    def get_queryset(self):
        """Queryset optimizado específico de Client"""
        user = self.request.user
        return self.client_service.get_base_queryset(user).distinct()

    def get_actives_queryset(self, request):
        user = request.user
        queryset = self.client_service.get_base_queryset(user).filter(is_removed=False).distinct()

        filterset = ClientFilter(request.query_params, queryset=queryset)

        if not filterset.is_valid():
            raise ValidationError(filterset.errors)

        queryset = filterset.qs

        if self._quiere_lista_simple():
            queryset = queryset.prefetch_related(None).select_related(None).order_by('company')

        return queryset


    @transaction.atomic
    def create(self, request, *args, **kwargs):
        """Crear cliente optimizado - delega en perform_create"""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = self.client_service.create(serializer.validated_data)

        response_serializer = ClientSerializer(client)
        return Response(response_serializer.data, status=status.HTTP_200_OK)


    @transaction.atomic
    def update(self, request, *args, **kwargs):
        """Update optimizado con invalidación de cache"""
        partial = kwargs.pop('partial', False)

        instance = self.get_object()

        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)

        client = self.client_service.update(instance, serializer.validated_data)

        response_serializer = ClientSerializer(client)
        return Response(response_serializer.data, status=status.HTTP_200_OK)
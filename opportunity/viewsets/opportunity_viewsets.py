import logging

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction, IntegrityError
from django.utils.functional import cached_property
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError, APIException, PermissionDenied, NotFound
from rest_framework.permissions import IsAuthenticated, DjangoModelPermissions, AllowAny
from rest_framework.response import Response

from catalog.viewsets.base import CachedViewSet
from core.di import injector
from opportunity.models import Opportunity, CommercialActivity
from opportunity.permissions import CanAccessOpportunity
from opportunity.serializers import (
    OpportunitySerializer, OpportunityWriteSerializer,
    CommercialActivitySerializer
)
from opportunity.services.opportunity_service import OpportunityService
from project.services.work_cell_scope import user_in_opportunity_cell
from users.models import RoleScope
from users.services.access import resolve_scope

logger = logging.getLogger(__name__)

class OpportunityViewSet(CachedViewSet):
    model = Opportunity
    serializer_class = OpportunitySerializer

    permission_classes = [IsAuthenticated, DjangoModelPermissions, CanAccessOpportunity]

    # Configuración específica de Opportunity
    cache_prefix = "opportunity"  # Override del "catalog" por defecto

    # Configuración para invalidaciones automáticas
    write_serializer_class = OpportunityWriteSerializer  # Para invalidaciones automáticas
    read_serializer_class = OpportunitySerializer  # Para respuestas optimizadas

    @cached_property
    def opportunity_service(self) -> OpportunityService:
        return injector.get(OpportunityService)

    # --- OBJETO (detalle) SIN FILTRO DE ROL + chequeo de permiso de objeto ---
    def get_object(self):
        lookup = self.kwargs.get(self.lookup_url_kwarg or self.lookup_field)
        try:
            obj = self.opportunity_service.get_prefetched_queryset().get(**{self.lookup_field: lookup})
        except ObjectDoesNotExist:
            raise NotFound('Opportunity no encontrada.')

        # Si no hay autenticación habilitada, permitir acceso
        if not self.authentication_classes:
            return obj

        # chequeo de alcance (igual que en CanAccessOpportunity, por si cambias permisos)
        user = self.request.user

        # Si el usuario es anónimo y se permite acceso anónimo, retornar objeto
        if user.is_anonymous and AllowAny in self.permission_classes:
            return obj

        scope = resolve_scope(user)
        if user.is_superuser or scope == RoleScope.ALL:
            return obj
        if scope == RoleScope.OWNED and obj.agent_id == user.id:
            return obj
        if scope == RoleScope.WORKCELL:
            if user_in_opportunity_cell(user, obj):
                return obj
        raise PermissionDenied('No tienes permisos para esta oportunidad.')

        # checar permiso equivalente a tu add_filter_by_rol
        scope = resolve_scope(self.request.user)
        if self.request.user.is_superuser or scope == RoleScope.ALL:
            return obj
        if scope == RoleScope.OWNED and obj.agent_id == self.request.user.id:
            return obj
        if scope == RoleScope.WORKCELL:
            if user_in_opportunity_cell(self.request.user, obj):
                return obj
        raise PermissionDenied('No tienes permisos para esta oportunidad.')


    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'action', None) == 'list':
            return self.opportunity_service.get_filtered_queryset(user)
        return self.opportunity_service.get_prefetched_queryset()


    def get_serializer_class(self):
        return (
            self.read_serializer_class
            if self.action in ('list', 'retrieve')
            else self.write_serializer_class
        )

    def get_actives_queryset(self, request):
        # si esta función solo se usa para listados “activos”
        user = request.user
        return self.opportunity_service.get_filtered_queryset(user).filter(is_removed=False)


    @transaction.atomic
    def create(self, request, *args, **kwargs):
        try:
            user = request.user
            serializer = self.get_serializer(data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)

            files_documents = request.FILES.getlist('documents')
            self.opportunity_service.validate_files(files_documents)

            opportunity = self.opportunity_service.process_create(serializer, request, files_documents)

            # recarga con prefetch (sin rol) para devolver respuesta completa y consistente
            opportunity = self.opportunity_service.get_prefetched_queryset().get(pk=opportunity.pk)

            return Response(OpportunitySerializer(opportunity).data, status=status.HTTP_200_OK)

        except ValidationError as e:
            logger.exception(f"[ValidationError - create()] {e}")
            raise
        except IntegrityError as e:
            logger.exception(f"[IntegrityError - create()] {e}")
            raise ValidationError({
                'non_field_errors': ['Error de IntegrityError ValidationError en base de datos.']
            })
        except Exception as e:
            logger.exception(f"[ERROR - create()]{e}")
            raise APIException('Error - create() interno del servidor.')


    @transaction.atomic
    def update(self, request, *args, **kwargs):
        logger.debug("🚀 ENTRANDO AL UPDATE")
        try:
            user = self.request.user
            instance = self.get_object()
            partial = kwargs.pop('partial', request.method == 'PATCH')
            serializer = self.get_serializer(instance, data=request.data, partial=partial)
            serializer.is_valid(raise_exception=True)

            files = request.FILES.getlist('documents')
            self.opportunity_service.validate_files(files)
            logger.debug(f"🔍 REQUEST.FILES completo: {request.FILES}")
            logger.debug(f"🔍 REQUEST.FILES.keys(): {list(request.FILES.keys())}")
            logger.debug(f"🔍 FILES extraídos con getlist('documents'): {files}")
            logger.debug(f"🔍 Cantidad de archivos: {len(files)}")

            opportunity = self.opportunity_service.process_update(serializer, request.data, files)

            # recarga con prefetch (sin rol) para respuesta consistente
            opportunity = self.opportunity_service.get_prefetched_queryset().get(pk=opportunity.pk)

            return Response(OpportunitySerializer(opportunity).data, status=status.HTTP_200_OK)

        except ValidationError as e:
            raise
        except IntegrityError as e:
            logger.exception(f"[IntegrityError - update()] {e}")
            raise ValidationError({
                'non_field_errors': ['Error de integridad en base de datos.']
            })
        except PermissionDenied as e:
            logger.exception(f"[PermissionDenied - update()] {e}")
            raise
        except Exception as e:
            logger.exception(f"[ERROR - update()]{e}")
            raise APIException('Error interno del servidor.')

    @action(detail=True, methods=['post'], url_path='upload-documents')
    def upload_documents(self, request, pk=None):
        """Sube documentos a una oportunidad existente SIN reenviar el formulario.
        La subida a SharePoint es asíncrona: responde 202 y los documentos aparecen
        en `GET /opportunities/{id}/` en cuanto el worker termina."""
        opportunity = self.get_object()
        files = request.FILES.getlist('documents')
        if not files:
            raise ValidationError({'documents': ['Selecciona al menos un archivo.']})
        self.opportunity_service.validate_files(files)
        self.opportunity_service.upload_files_related(files, opportunity)
        return Response(
            {'queued': len(files), 'files': [f.name for f in files]},
            status=status.HTTP_202_ACCEPTED,
        )

    @transaction.atomic
    def partial_update(self, request, *args, **kwargs):
        kwargs['partial'] = True
        return self.update(request, *args, **kwargs)
class CommercialActivityViewSet(CachedViewSet):
    model = CommercialActivity
    serializer_class = CommercialActivitySerializer

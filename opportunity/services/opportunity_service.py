import logging
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import TypeVar

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, QuerySet
from django.utils import timezone
from injector import inject
from rest_framework.exceptions import ValidationError

import django_rq

from catalog.constants import StatusIDs, StatusPurchaseTypeIDs
from catalog.models import WorkCell
from opportunity.models import Opportunity, FinanceOpportunity, OpportunityDocument
from opportunity.services.base import BaseService
from opportunity.services.interfaces import AbstractFinanceOpportunityFactory
from opportunity.tasks import upload_to_sharepoint_db, delete_file_from_sharepoint_db
from project.services.work_cell_scope import (
    opportunity_access_q,
    effective_work_cell,
    resolve_work_cell,
)
from purchase.models import PurchaseStatus

T = TypeVar('T')
logger = logging.getLogger(__name__)


class OpportunityService(BaseService):

    @inject
    def __init__(self, finance_factory: AbstractFinanceOpportunityFactory):
        self.finance_factory = finance_factory

    # =========================================================
    # QUERYSETS
    # =========================================================

    def get_prefetched_queryset(self):
        return (
            Opportunity.objects
            .select_related(
                'status_opportunity',
                'contact__job',
                'currency',
                'agent', 'agent__profile',
                'project__project_status',
                'project__specialty',
                'project__subdivision__division',
                'project__work_cell__udn',
                'work_cell__udn',
                'opportunityType',
                'client__city',
                'client__business_group',
                'lost_opportunity',
            )
            .prefetch_related(
                Prefetch(
                    'documents',
                    queryset=OpportunityDocument.objects.only(
                        'id', 'file_name', 'sharepoint_url',
                        'uploaded_at', 'opportunity_id'
                    ),
                ),
                Prefetch(
                    'finance_data',
                    queryset=FinanceOpportunity.objects.only(
                        'id', 'earned_amount', 'cost_subtotal',
                        'order_closing_date', 'oc_number',
                        'cash_percentage', 'credit_percentage',
                        'opportunity_id', 'is_removed'
                    ),
                ),
                Prefetch(
                    'agent__workcell',
                    queryset=WorkCell.objects
                        .select_related('udn')
                        .only('id', 'name', 'udn_id'),
                ),
            )
        )

    def get_base_queryset(self, user):
        return self.add_filter_by_rol(
            user,
            self.get_prefetched_queryset(),
            owner_field='agent',
            workcell_q=opportunity_access_q
        )

    def get_filtered_queryset(self, user):
        queryset = self.get_base_queryset(user)
        visible_from = self._visible_from()
        if visible_from is not None:
            queryset = queryset.filter(created__gte=visible_from)
        return queryset.order_by('-created')

    def get_base_documents_queryset(self, user):
        """Documentos de las oportunidades que el usuario puede ver (mismo alcance que las oportunidades)."""
        return OpportunityDocument.objects.filter(
            opportunity__in=self.get_base_queryset(user).values('pk')
        )

    def get_filtered_documents_queryset(self, user):
        return self.get_base_documents_queryset(user).order_by('-uploaded_at')

    @staticmethod
    def _visible_from():
        """
        Fecha desde la cual se listan oportunidades (settings.OPPORTUNITIES_VISIBLE_FROM, AAAA-MM-DD,
        medianoche de la Ciudad de México). Devuelve None si no está configurada o es inválida.
        """
        raw = getattr(settings, 'OPPORTUNITIES_VISIBLE_FROM', None)
        if not raw:
            return None
        try:
            day = datetime.strptime(str(raw).strip(), '%Y-%m-%d')
        except ValueError:
            logger.error("OPPORTUNITIES_VISIBLE_FROM inválida (%r); se muestra todo.", raw)
            return None
        return day.replace(tzinfo=ZoneInfo('America/Mexico_City'))

    # =========================================================
    # CREATE
    # =========================================================

    def process_create(self, serializer, request, files=None) -> Opportunity:
        serializer.validated_data["date_status"] = timezone.now()

        # La oportunidad nace con la célula del vendedor (puede ser la dueña del
        # proyecto o una de sus células adicionales). Si no tiene acceso, se rechaza.
        work_cell = resolve_work_cell(
            request.user,
            serializer.validated_data.get("project"),
        )

        opportunity = serializer.save(
            agent=request.user,
            work_cell=work_cell,
            date_status=timezone.now()
        )

        PurchaseStatus.objects.update_or_create(
            opportunity=opportunity,
            defaults={
                'purchase_status_type_id': StatusPurchaseTypeIDs.PENDING,
            }
        )

        opportunity.refresh_from_db()

        self.upload_files_related(files, opportunity)

        return opportunity

    # =========================================================
    # UPDATE
    # =========================================================

    @staticmethod
    def _work_cell_for_new_project(instance: Opportunity, new_project):
        """Célula de la oportunidad cuando se le cambia el proyecto: se conserva la
        actual si el nuevo proyecto también es de esa célula; si no, la del vendedor
        asignado; y como último recurso la célula dueña del nuevo proyecto."""
        current = instance.work_cell_id
        if current is not None:
            allowed = {new_project.work_cell_id}
            allowed.update(new_project.shared_work_cells.values_list("pk", flat=True))
            if current in allowed:
                return instance.work_cell
        try:
            return resolve_work_cell(instance.agent, new_project)
        except ValidationError:
            return new_project.work_cell

    def process_update(self, serializer, request_data: dict, files=None) -> Opportunity:
        instance: Opportunity = serializer.instance
        validated_data = serializer.validated_data

        new_status = validated_data.get("status_opportunity")

        if new_status and new_status.id != instance.status_opportunity_id:
            validated_data["date_status"] = timezone.now()

        finance_data = validated_data.pop("finance_opportunity", {})

        new_project = validated_data.get("project")
        if new_project is not None and new_project.pk != instance.project_id:
            validated_data["work_cell"] = self._work_cell_for_new_project(instance, new_project)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.save()

        if new_status and new_status.id == StatusIDs.WON and finance_data:
            self.finance_factory.create_or_update(
                opportunity=instance,
                cost_subtotal=finance_data.get("cost_subtotal", 0),
                earned_amount=finance_data.get("earned_amount", 0),
                order_closing_date=finance_data.get("order_closing_date"),
                oc_number=finance_data.get("oc_number"),
                cash_percentage=finance_data.get("cash_percentage"),
                credit_percentage=finance_data.get("credit_percentage"),
            )

        instance.refresh_from_db()

        self.upload_files_related(files, instance)

        return instance

    # =========================================================
    # FILE VALIDATION
    # =========================================================

    MAX_FILE_SIZE = 4 * 1024 * 1024
    ALLOWED_EXTENSIONS = ('.pdf', '.doc', '.docx', '.xls', '.xlsx')

    @classmethod
    def validate_files(cls, files):
        """Valida todos los archivos antes de guardar nada y devuelve un error claro
        (en lugar de descartarlos en silencio). Lanza ValidationError si alguno no sirve."""
        errores = []
        for file in files or []:
            if file.size > cls.MAX_FILE_SIZE:
                errores.append(
                    f"{file.name}: excede el tamaño permitido (4 MB). "
                    f"Tamaño: {file.size / 1024 / 1024:.1f} MB."
                )
            elif not file.name.lower().endswith(cls.ALLOWED_EXTENSIONS):
                errores.append(
                    f"{file.name}: formato no permitido. Solo PDF, Word (.doc, .docx) "
                    f"y Excel (.xls, .xlsx)."
                )
        if errores:
            raise ValidationError({'documents': errores})

    def _validate_file(self, file):
        self.validate_files([file])

    # =========================================================
    # FILE UPLOAD (SEGURO)
    # =========================================================

    def upload_files_related(self, files, instance: Opportunity):
        if not files:
            logger.info("No hay archivos para subir")
            return

        for file in files:
            try:
                self._validate_file(file)
            except ValidationError as e:
                logger.error(f"Archivo {file.name} falló validación: {e}")
                continue

            file_data = file.read()
            file_name = file.name

            cell = effective_work_cell(instance)
            udn_name = (
                cell
                and getattr(cell, "udn", None)
                and getattr(cell.udn, "name", None)
            )

            if not udn_name:
                logger.error(f"No se pudo obtener UDN para {file_name}")
                continue

            logger.info(f"🔥 Preparando upload async para {file_name} en UDN {udn_name}")

            transaction.on_commit(
                lambda udn=udn_name,
                       opp_id=instance.id,
                       f_data=file_data,
                       f_name=file_name:
                django_rq.enqueue(upload_to_sharepoint_db, udn, opp_id, f_data, f_name)
            )

    # =========================================================
    # DELETE
    # =========================================================

    def delete_document(self, document: OpportunityDocument) -> dict:
        try:
            django_rq.enqueue(delete_file_from_sharepoint_db, document.sharepoint_url, document.id)
        except Exception as e:
            logger.error(f"Error al eliminar documento: {e}")

        return {
            "message": f"Documento '{document.file_name}' eliminado exitosamente"
        }

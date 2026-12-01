from django.db import models
from simple_history.models import HistoricalRecords

from catalog.models import StatusOpportunity, City, Currency, BaseModel, OpportunityType, LostOpportunityType, WorkCell
from client.models import Client
from contact.models import Contact
from project.models import Project
from model_utils.models import SoftDeletableModel, TimeStampedModel
from django.conf import settings


class Opportunity(BaseModel):
    name = models.CharField(unique=True, max_length=100)
    description = models.TextField(blank=True, null=True)
    closing_percentage = models.DecimalField(max_digits=5, blank=True, null=True,
                                             decimal_places=2, verbose_name="Porcentaje de cierre")
    amount = models.DecimalField(max_digits=12,
                                 decimal_places=2,
                                 blank=True, null=True,)
    requisition_number = models.CharField(max_length=100, verbose_name="Número de requisición",
                                          blank=True, null=True)
    date_reception = models.DateTimeField(blank=True, null=True, verbose_name="Fecha de recepción")
    sent_date = models.DateTimeField(blank=True, null=True, verbose_name="Fecha de enviado")
    date_limit_send = models.DateTimeField(auto_now_add=True,
                                           blank=True, null=True, verbose_name="Fecha límite de envío")
    date_status = models.DateTimeField(auto_now_add=True, verbose_name="Fecha del estado")
    order_closing_date = models.DateTimeField(blank=True, null=True, verbose_name="Fecha de cierre de orden")
    number_items = models.IntegerField(blank=True, null=True, verbose_name="Número de partidas")

    history = HistoricalRecords()

    status_opportunity = models.ForeignKey(
        StatusOpportunity,
        on_delete=models.DO_NOTHING
    )

    contact = models.ForeignKey(
        Contact,
        on_delete=models.DO_NOTHING
    )

    currency = models.ForeignKey(
        Currency,
        blank=True,
        null=True,
        on_delete=models.DO_NOTHING
    )

    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        verbose_name="Usuario asignado"
    )

    project = models.ForeignKey(
        Project,
        on_delete=models.DO_NOTHING
    )

    # Célula a la que pertenece esta oportunidad (define su UDN, su carpeta de
    # SharePoint y quién la ve). Nula = se usa la célula del proyecto.
    work_cell = models.ForeignKey(
        WorkCell,
        blank=True,
        null=True,
        on_delete=models.DO_NOTHING,
        related_name='opportunities',
        verbose_name="Célula de trabajo"
    )

    opportunityType = models.ForeignKey(
        OpportunityType,
        on_delete=models.DO_NOTHING
    )

    client = models.ForeignKey(
        Client,
        blank=True,
        null=True,
        on_delete=models.DO_NOTHING
    )

    lost_opportunity = models.ForeignKey(
        LostOpportunityType,
        blank=True,
        null=True,
        on_delete=models.DO_NOTHING
    )

    class Meta:
        db_table = 'opportunity_opportunities'
        verbose_name = "Oportunidad"
        verbose_name_plural = "Oportunidades"

    def __str__(self):
        return self.name

class CommercialActivity(BaseModel):
    name = models.CharField(unique=True, max_length=100)
    date_scheduled = models.DateTimeField(auto_now_add=True,
                                          verbose_name="Fecha programada")
    description = models.TextField(blank=True, null=True)

    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        blank=True,
        null=True,
        verbose_name="Usuario asignado"
    )

    opportunities = models.ManyToManyField(
        Opportunity,
        related_name='commercial_activities',
        verbose_name="Oportunidades asociadas",
        blank=True
    )

    class Meta:
        db_table = 'opportunity_commercial_activities'
        verbose_name = "Actividad comercial"
        verbose_name_plural = "Actividades comerciales"

    def __str__(self):
        return self.name

class FinanceOpportunity(BaseModel):
    earned_amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Monto ganado")
    cost_subtotal = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Costo subtotal")
    order_closing_date = models.DateTimeField(blank=True, verbose_name="Fecha de cierre de orden")
    oc_number = models.CharField(blank=True, null=True, verbose_name="Número de orden de compra cliente",
                                 max_length=255)

    cash_percentage = models.DecimalField(max_digits=5, blank=True, null=True,
                                             decimal_places=2, verbose_name="Porcentaje de contado")
    credit_percentage = models.DecimalField(max_digits=5, blank=True, null=True,
                                          decimal_places=2, verbose_name="Porcentaje de crédito")

    opportunity = models.OneToOneField(
        Opportunity,
        on_delete=models.DO_NOTHING,
        related_name = 'finance_data'
    )

    class Meta:
        db_table = 'opportunity_finance_opportunities'
        verbose_name = "Dato financiero de la oportunidad"
        verbose_name_plural = "Datos financieros de las oportunidades"

    def __str__(self):
        return f"Finanzas - {self.opportunity.name}"

class OpportunityDocument(models.Model):
    opportunity = models.ForeignKey(
        Opportunity,
        on_delete=models.CASCADE,
        related_name="documents"
    )
    file_name = models.CharField(max_length=255)
    sharepoint_url = models.URLField(max_length=1000)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "opportunity_documents"
        verbose_name = "Documento de oportunidad"
        verbose_name_plural = "Documentos de oportunidad"

    def __str__(self):
        return self.file_name
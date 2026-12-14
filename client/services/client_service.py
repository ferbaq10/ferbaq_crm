from django.db.models import Prefetch
from django.db.models import QuerySet

from client.models import Client
from client.services.interfaces import AbstractClientFactory
from opportunity.services.base import BaseService
from project.models import Project
from project.services.work_cell_scope import client_access_q


class ClientService(AbstractClientFactory, BaseService):
    def create(self, validated_data: dict) -> Client:
        project_ids = validated_data.pop('projects', [])
        instance = Client.objects.create(**validated_data)

        if project_ids:
            instance.projects.set(project_ids)

        return instance

    def update(self, instance: Client, validated_data: dict) -> Client:
        project_ids = validated_data.pop('projects', None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if project_ids is not None:
            instance.projects.set(project_ids)

        return instance

    def get_base_queryset(self, user) -> QuerySet:
        # Queryset de Projects con FKs que se necesita en el serializer
        project_qs = Project.objects.select_related(
            'work_cell__udn',
            'specialty',
            'subdivision',
            'project_status'
        )

        queryset = (
            Client.objects
            .select_related('city', 'business_group')
            .prefetch_related(
                Prefetch('projects', queryset=project_qs)
            )
        )

        return self.add_filter_by_rol(user, queryset,
                                      workcell_q=client_access_q,
                                      owner_q=client_access_q)

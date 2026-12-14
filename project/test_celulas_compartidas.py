"""Pruebas: proyecto usado por varias células (célula dueña + células con acceso).

Cubre lo nuevo y, sobre todo, que lo que ya funcionaba siga igual.
"""
import importlib
from io import BytesIO
from unittest import mock

from django.apps import apps as django_apps
from django.contrib.auth.models import Group, Permission, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from catalog.models import (
    BusinessGroup, Division, OpportunityType, ProjectStatus, PurchaseStatusType,
    StatusOpportunity, Subdivision, UDN, WorkCell, WorkCellUser,
)
from client.models import Client
from contact.models import Contact
from opportunity.models import Opportunity
from project.models import Project
from project.services.work_cell_scope import resolve_work_cell
from users.models import RolePolicy, RoleScope


class Base(TestCase):
    def setUp(self):
        self.udn_a = UDN.objects.create(name='Centro')
        self.udn_b = UDN.objects.create(name='Noroeste')
        self.c1 = WorkCell.objects.create(name='Célula 1', udn=self.udn_a)
        self.c2 = WorkCell.objects.create(name='Célula 2', udn=self.udn_b)
        self.c3 = WorkCell.objects.create(name='Célula 3', udn=self.udn_b)
        division = Division.objects.create(name='D1')
        sub = Subdivision.objects.create(name='S1', division=division)
        estado = ProjectStatus.objects.create(name='Activo')
        grupo = BusinessGroup.objects.create(name='G1')
        # P_C2 es de la célula 2; P_C1 de la 1 (sin compartir)
        self.p_c2 = Project.objects.create(name='Proyecto de C2', project_status=estado, subdivision=sub, work_cell=self.c2)
        self.p_c1 = Project.objects.create(name='Proyecto de C1', project_status=estado, subdivision=sub, work_cell=self.c1)
        self.cli = Client.objects.create(rfc='AAA010101AAA', company='Cliente Uno', id_client=1, business_group=grupo)
        self.cli.projects.add(self.p_c2, self.p_c1)
        self.cto = Contact.objects.create(name='Ana Contacto', email='ana@x.com')
        self.cto.clients.add(self.cli)

        self.status = StatusOpportunity.objects.create(name='Registrada')
        self.tipo = OpportunityType.objects.create(name='Nueva')
        PurchaseStatusType.objects.create(id=1, name='Pendiente')

        self.admin = User.objects.create_superuser('root', 'r@x.com', 'x')
        grupo_v, _ = Group.objects.get_or_create(name='vendedores')
        RolePolicy.objects.create(group=grupo_v, scope=RoleScope.WORKCELL)
        self.vend1 = self._vendedor('vend1', self.c1, grupo_v)
        self.vend2 = self._vendedor('vend2', self.c2, grupo_v)
        self.vend3 = self._vendedor('vend3', self.c3, grupo_v)
        self.api = APIClient()

    def _vendedor(self, username, celula, grupo):
        u = User.objects.create_user(username, f'{username}@x.com', 'x')
        u.groups.add(grupo)
        WorkCellUser.objects.create(user=u, work_cell=celula)
        for codename in ('view_project', 'view_client', 'view_contact', 'view_opportunity',
                         'add_opportunity', 'change_opportunity', 'view_activitylog'):
            perm = Permission.objects.filter(codename=codename).first()
            if perm:
                u.user_permissions.add(perm)
        return u

    def get(self, user, url):
        self.api.force_authenticate(user)
        return self.api.get(url)

    def ids(self, user, url):
        r = self.get(user, url)
        self.assertEqual(r.status_code, 200, r.content)
        return sorted(x['id'] for x in r.json())

    def payload(self, project, name='Oportunidad de prueba'):
        return {
            'name': name, 'project': project.id, 'contact': self.cto.id, 'client': self.cli.id,
            'opportunityType': self.tipo.id, 'status_opportunity': self.status.id,
        }

    def crear(self, user, project, name='Oportunidad de prueba'):
        self.api.force_authenticate(user)
        return self.api.post('/endpoint/opportunities/', self.payload(project, name), format='json')


class ProyectosSinCompartirIgualQueAntes(Base):
    """Regresión: sin células adicionales todo se comporta como siempre."""

    def test_cada_vendedor_ve_solo_los_proyectos_de_su_celula(self):
        self.assertEqual(self.ids(self.vend1, '/endpoint/projects/actives/'), [self.p_c1.id])
        self.assertEqual(self.ids(self.vend2, '/endpoint/projects/actives/'), [self.p_c2.id])
        self.assertEqual(self.ids(self.vend3, '/endpoint/projects/actives/'), [])

    def test_admin_ve_todos(self):
        self.assertEqual(self.ids(self.admin, '/endpoint/projects/actives/'), sorted([self.p_c1.id, self.p_c2.id]))

    def test_la_celula_dueña_crea_la_oportunidad_con_su_celula(self):
        r = self.crear(self.vend2, self.p_c2)
        self.assertEqual(r.status_code, 200, r.content)
        opp = Opportunity.objects.get(pk=r.json()['id'])
        self.assertEqual(opp.work_cell_id, self.c2.id)
        self.assertEqual(r.json()['udn_name'], 'Noroeste')

    def test_vendedor_ajeno_no_puede_crear_en_proyecto_que_no_es_de_su_celula(self):
        r = self.crear(self.vend1, self.p_c2)
        self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual(Opportunity.objects.count(), 0)

    def test_admin_crea_en_cualquier_proyecto_con_la_celula_dueña(self):
        r = self.crear(self.admin, self.p_c2)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Opportunity.objects.get().work_cell_id, self.c2.id)


class ProyectoCompartido(Base):
    def setUp(self):
        super().setUp()
        self.p_c2.shared_work_cells.add(self.c1)        # C1 también puede usar el proyecto de C2

    def test_la_celula_adicional_ya_ve_el_proyecto_y_la_ajena_no(self):
        self.assertIn(self.p_c2.id, self.ids(self.vend1, '/endpoint/projects/actives/'))
        self.assertEqual(self.ids(self.vend3, '/endpoint/projects/actives/'), [])

    def test_sin_duplicados_si_la_celula_es_dueña_y_adicional_de_proyectos_distintos(self):
        ids = self.get(self.vend1, '/endpoint/projects/actives/').json()
        self.assertEqual(len(ids), len({p['id'] for p in ids}))

    def test_clientes_y_contactos_del_proyecto_compartido_se_ven(self):
        self.assertEqual(self.ids(self.vend1, f'/endpoint/clients/actives/?project={self.p_c2.id}&simple=1'), [self.cli.id])
        self.assertEqual(self.ids(self.vend1, f'/endpoint/contacts/actives/?project={self.p_c2.id}&simple=1'), [self.cto.id])
        self.assertEqual(self.ids(self.vend3, '/endpoint/clients/actives/?simple=1'), [])

    def test_la_oportunidad_nace_en_la_celula_del_vendedor_no_en_la_del_proyecto(self):
        r = self.crear(self.vend1, self.p_c2)
        self.assertEqual(r.status_code, 200, r.content)
        opp = Opportunity.objects.get()
        self.assertEqual(opp.work_cell_id, self.c1.id)
        self.assertEqual(r.json()['udn_name'], 'Centro')           # UDN de la célula 1, no la del proyecto
        self.assertEqual(r.json()['work_cell_name'], 'Célula 1')

    def test_cada_celula_ve_solo_sus_oportunidades_del_proyecto(self):
        o1 = self.crear(self.vend1, self.p_c2, 'Opp de C1').json()['id']
        o2 = self.crear(self.vend2, self.p_c2, 'Opp de C2').json()['id']
        self.assertEqual(self.ids(self.vend1, '/endpoint/opportunities/'), [o1])      # su propia oportunidad no desaparece
        self.assertEqual(self.ids(self.vend2, '/endpoint/opportunities/'), [o2])
        self.assertEqual(self.ids(self.vend3, '/endpoint/opportunities/'), [])
        self.assertEqual(self.ids(self.admin, '/endpoint/opportunities/'), sorted([o1, o2]))

    def test_el_detalle_respeta_la_celula_de_la_oportunidad(self):
        o2 = self.crear(self.vend2, self.p_c2, 'Opp de C2').json()['id']
        self.assertEqual(self.get(self.vend2, f'/endpoint/opportunities/{o2}/').status_code, 200)
        self.assertEqual(self.get(self.vend1, f'/endpoint/opportunities/{o2}/').status_code, 403)

    def test_tercera_celula_sigue_sin_poder_crear(self):
        self.assertEqual(self.crear(self.vend3, self.p_c2).status_code, 400)

    def test_documentos_van_a_la_carpeta_de_la_udn_de_la_oportunidad(self):
        opp_id = self.crear(self.vend1, self.p_c2).json()['id']
        opp = Opportunity.objects.get(pk=opp_id)
        from opportunity.services.opportunity_service import OpportunityService
        servicio = OpportunityService.__new__(OpportunityService)
        archivo = SimpleUploadedFile('doc.pdf', b'%PDF-1.4 x', content_type='application/pdf')
        with mock.patch('opportunity.services.opportunity_service.django_rq.enqueue') as enc, \
                self.captureOnCommitCallbacks(execute=True):
            servicio.upload_files_related([archivo], opp)
        self.assertEqual(enc.call_args[0][1], 'Centro')

    def test_cambiar_el_proyecto_conserva_la_celula_si_sigue_siendo_valida(self):
        opp_id = self.crear(self.vend1, self.p_c2).json()['id']
        self.api.force_authenticate(self.vend1)
        r = self.api.patch(f'/endpoint/opportunities/{opp_id}/', {'project': self.p_c1.id}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Opportunity.objects.get(pk=opp_id).work_cell_id, self.c1.id)

    def test_quitar_el_acceso_no_borra_oportunidades_existentes_de_la_celula(self):
        o1 = self.crear(self.vend1, self.p_c2, 'Opp de C1').json()['id']
        self.p_c2.shared_work_cells.remove(self.c1)
        self.assertEqual(self.ids(self.vend1, '/endpoint/opportunities/'), [o1])   # sigue viendo la que ya tenía


class OportunidadesAnteriores(Base):
    """Datos creados antes del cambio (sin célula propia) siguen funcionando."""

    def _vieja(self, project, agent, name='Vieja'):
        opp = Opportunity.objects.create(
            name=name, project=project, contact=self.cto, client=self.cli,
            opportunityType=self.tipo, status_opportunity=self.status, agent=agent,
        )
        Opportunity.objects.filter(pk=opp.pk).update(work_cell=None)
        return opp

    def test_sin_celula_propia_se_usa_la_del_proyecto(self):
        vieja = self._vieja(self.p_c2, self.vend2)
        self.assertEqual(self.ids(self.vend2, '/endpoint/opportunities/'), [vieja.id])
        self.assertEqual(self.ids(self.vend1, '/endpoint/opportunities/'), [])
        r = self.get(self.vend2, f'/endpoint/opportunities/{vieja.id}/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['udn_name'], 'Noroeste')

    def test_la_migracion_de_datos_copia_la_celula_del_proyecto_y_es_idempotente(self):
        vieja = self._vieja(self.p_c2, self.vend2)
        otra = self._vieja(self.p_c1, self.vend1, 'Otra vieja')
        modulo = importlib.import_module('opportunity.migrations.0013_backfill_opportunity_work_cell')
        modulo.copiar_celula_del_proyecto(django_apps, None)
        modulo.copiar_celula_del_proyecto(django_apps, None)
        vieja.refresh_from_db(); otra.refresh_from_db()
        self.assertEqual(vieja.work_cell_id, self.c2.id)
        self.assertEqual(otra.work_cell_id, self.c1.id)

    def test_la_migracion_no_pisa_una_celula_ya_asignada(self):
        vieja = self._vieja(self.p_c2, self.vend2)
        Opportunity.objects.filter(pk=vieja.pk).update(work_cell=self.c1)
        modulo = importlib.import_module('opportunity.migrations.0013_backfill_opportunity_work_cell')
        modulo.copiar_celula_del_proyecto(django_apps, None)
        vieja.refresh_from_db()
        self.assertEqual(vieja.work_cell_id, self.c1.id)


class FormularioDeProyectos(Base):
    def test_se_guardan_varias_celulas_con_acceso(self):
        self.api.force_authenticate(self.admin)
        r = self.api.patch(f'/endpoint/projects/{self.p_c2.id}/',
                           {'shared_work_cells': [self.c1.id, self.c3.id]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(sorted(c['id'] for c in r.json()['shared_work_cells']), sorted([self.c1.id, self.c3.id]))
        self.assertEqual(set(self.p_c2.shared_work_cells.values_list('id', flat=True)), {self.c1.id, self.c3.id})

    def test_la_celula_dueña_se_ignora_si_viene_en_la_lista(self):
        self.api.force_authenticate(self.admin)
        r = self.api.patch(f'/endpoint/projects/{self.p_c2.id}/',
                           {'shared_work_cells': [self.c2.id, self.c1.id, self.c1.id]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(list(self.p_c2.shared_work_cells.values_list('id', flat=True)), [self.c1.id])

    def test_editar_sin_mandar_la_lista_no_borra_las_celulas_adicionales(self):
        self.p_c2.shared_work_cells.add(self.c1)
        self.api.force_authenticate(self.admin)
        r = self.api.patch(f'/endpoint/projects/{self.p_c2.id}/', {'description': 'Descripción larga de prueba'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(list(self.p_c2.shared_work_cells.values_list('id', flat=True)), [self.c1.id])

    def test_la_lista_de_proyectos_expone_las_celulas_con_acceso(self):
        self.p_c2.shared_work_cells.add(self.c1)
        r = self.get(self.admin, f'/endpoint/projects/{self.p_c2.id}/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([c['id'] for c in r.json()['shared_work_cells']], [self.c1.id])

    def test_crear_proyecto_sin_celulas_adicionales_sigue_funcionando(self):
        self.api.force_authenticate(self.admin)
        r = self.api.post('/endpoint/projects/', {
            'name': 'Nuevo proyecto', 'work_cell': self.c1.id, 'subdivision': self.p_c1.subdivision_id,
            'project_status': self.p_c1.project_status_id,
        }, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['shared_work_cells'], [])


class ResolverCelda(Base):
    def test_prefiere_la_celula_dueña_si_el_usuario_esta_en_ambas(self):
        WorkCellUser.objects.create(user=self.vend1, work_cell=self.c2)
        self.p_c2.shared_work_cells.add(self.c1)
        self.assertEqual(resolve_work_cell(self.vend1, self.p_c2), self.c2)

    def test_rechaza_con_mensaje_claro(self):
        with self.assertRaises(ValidationError) as ctx:
            resolve_work_cell(self.vend1, self.p_c2)
        self.assertIn('No tienes acceso', str(ctx.exception.detail))


class BitacoraYCompras(Base):
    """Bitácora de actividades y compras también respetan la célula."""

    def setUp(self):
        super().setUp()
        self.p_c2.shared_work_cells.add(self.c1)

    def _actividad(self, project):
        from activity_log.models import ActivityLog
        return ActivityLog.objects.create(project=project, contact=self.cto)

    def test_bitacora_proyecto_compartido_y_sin_compartir(self):
        a_compartida = self._actividad(self.p_c2)
        a_propia = self._actividad(self.p_c1)
        self.assertEqual(self.ids(self.vend1, '/endpoint/activities-log/'), sorted([a_compartida.id, a_propia.id]))
        self.assertEqual(self.ids(self.vend2, '/endpoint/activities-log/'), [a_compartida.id])
        self.assertEqual(self.ids(self.vend3, '/endpoint/activities-log/'), [])

    def test_bitacora_sin_compartir_queda_como_antes(self):
        self.p_c2.shared_work_cells.clear()
        a = self._actividad(self.p_c2)
        self.assertEqual(self.ids(self.vend1, '/endpoint/activities-log/'), [])
        self.assertEqual(self.ids(self.vend2, '/endpoint/activities-log/'), [a.id])

    def test_compras_filtra_por_celula_de_la_oportunidad(self):
        from purchase.services.purchase_service import PurchaseService
        o1 = self.crear(self.vend1, self.p_c2, 'Opp C1').json()['id']
        o2 = self.crear(self.vend2, self.p_c2, 'Opp C2').json()['id']
        servicio = PurchaseService.__new__(PurchaseService)
        ids1 = sorted(servicio.get_base_optimized_queryset(self.vend1).values_list('id', flat=True))
        ids2 = sorted(servicio.get_base_optimized_queryset(self.vend2).values_list('id', flat=True))
        ids3 = list(servicio.get_base_optimized_queryset(self.vend3).values_list('id', flat=True))
        self.assertEqual(ids1, [o1])
        self.assertEqual(ids2, [o2])
        self.assertEqual(ids3, [])

"""Pruebas: listas ligeras (?simple=1) de contactos y clientes para el formulario de oportunidad."""
from django.contrib.auth.models import Group, User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from catalog.models import BusinessGroup, Division, ProjectStatus, Subdivision, UDN, WorkCell, WorkCellUser
from client.models import Client
from contact.models import Contact
from project.models import Project
from users.models import RolePolicy, RoleScope


class Base(TestCase):
    def setUp(self):
        udn = UDN.objects.create(name='Noroeste')
        self.celda1 = WorkCell.objects.create(name='Célula 1', udn=udn)
        self.celda2 = WorkCell.objects.create(name='Célula 2', udn=udn)
        division = Division.objects.create(name='D1')
        sub = Subdivision.objects.create(name='S1', division=division)
        estado = ProjectStatus.objects.create(name='Activo')
        grupo = BusinessGroup.objects.create(name='G1')
        self.p1 = Project.objects.create(name='Proyecto 1', project_status=estado, subdivision=sub, work_cell=self.celda1)
        self.p2 = Project.objects.create(name='Proyecto 2', project_status=estado, subdivision=sub, work_cell=self.celda2)
        self.c1 = Client.objects.create(rfc='AAA010101AAA', company='Cliente Uno', id_client=1, business_group=grupo)
        self.c2 = Client.objects.create(rfc='BBB010101BBB', company='Cliente Dos', id_client=2, business_group=grupo)
        self.c1.projects.add(self.p1)
        self.c2.projects.add(self.p2)
        self.k1 = Contact.objects.create(name='Ana Contacto', email='ana@x.com')
        self.k2 = Contact.objects.create(name='Beto Contacto', email='beto@x.com')
        self.k1.clients.add(self.c1)
        self.k2.clients.add(self.c2)

        self.admin = User.objects.create_superuser('root', 'r@x.com', 'x')
        grupo_v, _ = Group.objects.get_or_create(name='vendedores')
        RolePolicy.objects.create(group=grupo_v, scope=RoleScope.WORKCELL)
        self.vend = User.objects.create_user('vend1', 'v@x.com', 'x')
        self.vend.groups.add(grupo_v)
        WorkCellUser.objects.create(user=self.vend, work_cell=self.celda1)
        self.api = APIClient()

    def get(self, user, url):
        self.api.force_authenticate(user)
        return self.api.get(url)


class ContactosSimpleTests(Base):
    def test_lista_ligera_solo_trae_campos_planos(self):
        r = self.get(self.admin, f'/endpoint/contacts/actives/?project={self.p1.id}&simple=1')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([c['name'] for c in r.json()], ['Ana Contacto'])
        self.assertNotIn('clients', r.json()[0])
        self.assertNotIn('job', r.json()[0])

    def test_sin_simple_sigue_igual(self):
        r = self.get(self.admin, f'/endpoint/contacts/actives/?project={self.p1.id}')
        self.assertEqual(r.status_code, 200)
        self.assertIn('clients', r.json()[0])
        self.assertEqual(r.json()[0]['clients'][0]['company'], 'Cliente Uno')

    def test_el_filtro_por_proyecto_se_conserva_en_modo_simple(self):
        ids = [c['id'] for c in self.get(self.admin, f'/endpoint/contacts/actives/?project={self.p2.id}&simple=1').json()]
        self.assertEqual(ids, [self.k2.id])

    def test_sin_duplicados_cuando_hay_varios_clientes_del_mismo_proyecto(self):
        extra = Client.objects.create(rfc='CCC010101CCC', company='Cliente Tres', id_client=3, business_group=self.c1.business_group)
        extra.projects.add(self.p1)
        self.k1.clients.add(extra)
        r = self.get(self.admin, f'/endpoint/contacts/actives/?project={self.p1.id}&simple=1')
        self.assertEqual([c['id'] for c in r.json()], [self.k1.id])

    def test_alcance_por_celula_se_respeta(self):
        r = self.get(self.vend, '/endpoint/contacts/actives/?simple=1')
        self.assertEqual([c['name'] for c in r.json()], ['Ana Contacto'])      # la célula 2 no se ve

    def test_usa_pocas_consultas(self):
        for i in range(20):
            k = Contact.objects.create(name=f'Contacto {i}')
            k.clients.add(self.c1)
        with CaptureQueriesContext(connection) as simple:
            self.get(self.admin, f'/endpoint/contacts/actives/?project={self.p1.id}&simple=1')
        with CaptureQueriesContext(connection) as completa:
            self.get(self.admin, f'/endpoint/contacts/actives/?project={self.p1.id}')
        self.assertLessEqual(len(simple), 6)
        self.assertLess(len(simple), len(completa))

    def test_filtro_invalido_responde_400_y_no_revienta(self):
        r = self.get(self.admin, '/endpoint/contacts/actives/?project=abc&simple=1')
        self.assertEqual(r.status_code, 400)


class ClientesSimpleTests(Base):
    def test_lista_ligera(self):
        r = self.get(self.admin, f'/endpoint/clients/actives/?contact={self.k1.id}&simple=1')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([c['company'] for c in r.json()], ['Cliente Uno'])
        self.assertNotIn('projects', r.json()[0])
        self.assertNotIn('city', r.json()[0])

    def test_sin_simple_sigue_igual(self):
        r = self.get(self.admin, f'/endpoint/clients/actives/?contact={self.k1.id}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()[0]['company'], 'Cliente Uno')
        self.assertIn('classification', r.json()[0])          # la forma anterior no cambia

    def test_alcance_por_celula_se_respeta(self):
        r = self.get(self.vend, '/endpoint/clients/actives/?simple=1')
        self.assertEqual([c['company'] for c in r.json()], ['Cliente Uno'])

    def test_filtro_invalido_responde_400(self):
        r = self.get(self.admin, '/endpoint/clients/actives/?contact=abc&simple=1')
        self.assertEqual(r.status_code, 400)

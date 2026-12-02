"""Pruebas: documentos de oportunidades (validación clara y subida sin reenviar el formulario)."""
from decimal import Decimal
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile

from opportunity.models import Opportunity
from project.test_celulas_compartidas import Base


def archivo(nombre, contenido=b'x' * 10):
    return SimpleUploadedFile(nombre, contenido)


class DocumentosTests(Base):
    def crear_con(self, user, archivos):
        self.api.force_authenticate(user)
        datos = self.payload(self.p_c2)
        datos['documents'] = archivos
        return self.api.post('/endpoint/opportunities/', datos, format='multipart')

    def test_acepta_doc_y_xls_como_promete_el_formulario(self):
        with mock.patch('opportunity.services.opportunity_service.django_rq.enqueue') as enc, \
                self.captureOnCommitCallbacks(execute=True):
            r = self.crear_con(self.vend2, [archivo('a.doc'), archivo('b.xls'), archivo('c.pdf')])
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(enc.call_count, 3)

    def test_formato_no_permitido_responde_400_con_el_nombre_y_no_crea_nada(self):
        with mock.patch('opportunity.services.opportunity_service.django_rq.enqueue') as enc:
            r = self.crear_con(self.vend2, [archivo('virus.exe'), archivo('ok.pdf')])
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn('virus.exe', str(r.json()))
        self.assertEqual(Opportunity.objects.count(), 0)
        enc.assert_not_called()

    def test_archivo_mayor_a_4mb_responde_400(self):
        r = self.crear_con(self.vend2, [archivo('grande.pdf', b'x' * (4 * 1024 * 1024 + 1))])
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn('grande.pdf', str(r.json()))
        self.assertEqual(Opportunity.objects.count(), 0)


class SubidaSinReenviarFormulario(Base):
    def setUp(self):
        super().setUp()
        self.opp_id = self.crear(self.vend2, self.p_c2, 'Opp con datos').json()['id']
        Opportunity.objects.filter(pk=self.opp_id).update(amount=Decimal('1500.00'))
        self.url = f'/endpoint/opportunities/{self.opp_id}/upload-documents/'

    def subir(self, user, archivos):
        self.api.force_authenticate(user)
        return self.api.post(self.url, {'documents': archivos}, format='multipart')

    def test_sube_y_responde_202_sin_tocar_los_datos_de_la_oportunidad(self):
        antes = Opportunity.objects.values('amount', 'currency_id', 'status_opportunity_id', 'name').get(pk=self.opp_id)
        with mock.patch('opportunity.services.opportunity_service.django_rq.enqueue') as enc, \
                self.captureOnCommitCallbacks(execute=True):
            r = self.subir(self.vend2, [archivo('uno.pdf'), archivo('dos.xls')])
        self.assertEqual(r.status_code, 202, r.content)
        self.assertEqual(r.json()['queued'], 2)
        self.assertEqual(enc.call_count, 2)
        self.assertEqual(enc.call_args_list[0][0][1], 'Noroeste')
        despues = Opportunity.objects.values('amount', 'currency_id', 'status_opportunity_id', 'name').get(pk=self.opp_id)
        self.assertEqual(antes, despues)

    def test_sin_archivos_responde_400(self):
        self.api.force_authenticate(self.vend2)
        r = self.api.post(self.url, {}, format='multipart')
        self.assertEqual(r.status_code, 400, r.content)

    def test_formato_invalido_responde_400_y_no_encola(self):
        with mock.patch('opportunity.services.opportunity_service.django_rq.enqueue') as enc, \
                self.captureOnCommitCallbacks(execute=True):
            r = self.subir(self.vend2, [archivo('foto.png')])
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn('foto.png', str(r.json()))
        enc.assert_not_called()

    def test_otra_celula_no_puede_subir_a_esta_oportunidad(self):
        with mock.patch('opportunity.services.opportunity_service.django_rq.enqueue') as enc, \
                self.captureOnCommitCallbacks(execute=True):
            r = self.subir(self.vend1, [archivo('uno.pdf')])
        self.assertEqual(r.status_code, 403, r.content)
        enc.assert_not_called()

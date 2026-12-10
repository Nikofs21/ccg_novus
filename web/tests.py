"""Pantallas: permisos, borrador solo para Novus, filtros, registro de uso diario y formatos."""
import datetime as dt

from django.core.management import call_command
from django.test import TestCase

from acceso.models import MembresiaObra, Rol, UsoDiario, Usuario
from cargas import servicios as servicios_carga
from cargas import tests as ct
from cargas.importador import importar
from obras.models import Cuenta, Empresa, Obra
from proyecciones import servicios as sp

from .templatetags.ccg import mm, mm_signo, pct

D = dt.datetime


class PantallasTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('crear_roles', verbosity=0)
        befco = Empresa.objects.create(nombre='BEFCO', codigo='BEFCO')
        cls.obra = Obra.objects.create(empresa=befco, codigo='371', nombre='San Francisco', sistema_origen='iConstruye')
        cls.otra = Obra.objects.create(empresa=befco, codigo='374', nombre='Lira', sistema_origen='iConstruye')
        cls.novus = Usuario.objects.create_user('novus@x.cl', nombre='Nico', apellido='F', es_novus=True)
        cls.admin = Usuario.objects.create_user('admin@x.cl', nombre='Ana', apellido='O', rol=Rol.objects.get(codigo='administrador_obra'))
        MembresiaObra.objects.create(usuario=cls.admin, obra=cls.obra)
        res = importar(ct.archivo(ct.hojas_base()), cls.obra, cls.novus)
        servicios_carga.publicar(res.carga, cls.novus)
        # proyección de M.01 bajo el comprometido (20.000) -> alerta
        sp.guardar_proyeccion(Cuenta.objects.get(obra=cls.obra, cc='M.01'), cls.novus, 15000, [], version=0)
        sp.guardar_proyeccion(Cuenta.objects.get(obra=cls.obra, cc='M.02'), cls.novus, 5000, [], version=0)  # sobre su comprometido
        sp.cerrar_periodo(cls.obra, dt.date(2026, 11, 1), cls.novus)
        sp.guardar_concepto(cls.obra, cls.novus, 'Estimación reajuste', '=1000000*0.5')
        sp.comentar_obra(cls.obra, dt.date(2026, 11, 1), cls.novus, 'Posible multa no considerada')
        cls.borrador = importar(ct.archivo(ct.hojas_base(fecha_corte=D(2026, 11, 27))), cls.obra, cls.novus).carga

    def test_novus_ve_todo(self):
        self.client.force_login(self.novus)
        r = self.client.get('/')
        self.assertContains(r, 'San Francisco')
        self.assertContains(r, 'Lira')
        r = self.client.get(f'/obras/{self.obra.pk}/')
        self.assertContains(r, 'Resultado final')
        self.assertContains(r, 'Estimación reajuste')
        self.assertContains(r, 'Posible multa no considerada')
        self.assertContains(r, 'Comprometido mayor que proyección')
        self.assertContains(r, 'venta − proyección')
        self.assertContains(r, 'vs mes anterior')  # hay un cierre con resultado
        self.assertContains(r, 'Resultado final')  # la obra tiene un concepto del resultado
        self.assertContains(self.client.get(f'/obras/{self.obra.pk}/?grafico=acum'), 'GAN − GAS acumulado')
        self.assertContains(self.client.get(f'/obras/{self.otra.pk}/'), 'todavía no tiene una carga publicada')

    def test_cliente_ve_solo_sus_obras(self):
        self.client.force_login(self.admin)
        r = self.client.get('/')
        self.assertContains(r, 'San Francisco')
        self.assertNotContains(r, 'Lira')
        self.assertEqual(self.client.get(f'/obras/{self.obra.pk}/').status_code, 200)
        self.assertEqual(self.client.get(f'/obras/{self.otra.pk}/').status_code, 403)
        self.assertEqual(self.client.get(f'/obras/{self.otra.pk}/cuentas/').status_code, 403)

    def test_borrador_solo_para_novus(self):
        self.client.force_login(self.novus)
        r = self.client.get(f'/obras/{self.obra.pk}/?carga={self.borrador.pk}')
        self.assertContains(r, 'Borrador')
        self.assertContains(r, '27-11-2026')
        self.client.force_login(self.admin)
        r = self.client.get(f'/obras/{self.obra.pk}/?carga={self.borrador.pk}')
        self.assertNotContains(r, '27-11-2026')
        self.assertContains(r, '09-11-2026')

    def test_cuentas_filtros(self):
        self.client.force_login(self.admin)
        url = f'/obras/{self.obra.pk}/cuentas/'
        r = self.client.get(url)
        self.assertContains(r, 'M.01')
        self.assertContains(r, 'M.02')
        r = self.client.get(url + '?alerta=neg')
        self.assertContains(r, 'M.01')
        self.assertNotContains(r, '>M.02<')
        r = self.client.get(url + '?q=fierro')
        self.assertContains(r, 'M.02')
        self.assertNotContains(r, '>M.01<')

    def test_registro_de_uso_diario(self):
        self.client.force_login(self.admin)
        for _ in range(3):
            self.client.get(f'/obras/{self.obra.pk}/')
        self.client.get('/')
        uso = UsoDiario.objects.get(usuario=self.admin, obra=self.obra)
        self.assertEqual(uso.paginas, 3)
        self.assertTrue(UsoDiario.objects.filter(usuario=self.admin, obra=None).exists())
        self.client.get(f'/obras/{self.otra.pk}/')  # 403: no se registra
        self.assertFalse(UsoDiario.objects.filter(usuario=self.admin, obra=self.otra).exists())


class FormatosTest(TestCase):
    def test_millones_formato_chileno(self):
        self.assertEqual(mm(1234567890), '1.234,6')
        self.assertEqual(mm(-622000000), '−622,0')
        self.assertEqual(mm(None), '—')
        self.assertEqual(mm_signo(17500000), '+17,5')
        self.assertEqual(mm_signo(-30000), '0,0')
        self.assertEqual(pct(0.513), '51,3 %')

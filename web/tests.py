"""Pantallas: permisos, borrador solo para Novus, filtros, registro de uso diario y formatos."""
import datetime as dt
import json
import shutil
from unittest import skipUnless

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from acceso.models import MembresiaObra, Rol, UsoDiario, Usuario
from cargas import servicios as servicios_carga
from cargas import tests as ct
from cargas.importador import importar
from obras.models import Cuenta, Empresa, Obra
from proyecciones import servicios as sp
from proyecciones.models import Comentario, Proyeccion

from . import graficos
from .datos import factores, serie_gangas
from .ficha import Partida, _cantidad_y_pu, es_mano_de_obra, insumos_para_hojita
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


class FichaTest(TestCase):
    """Ficha de cuenta: lo que muestra, quién edita y que el servidor solo guarde lo que se vio en pantalla."""

    @classmethod
    def setUpTestData(cls):
        call_command('crear_roles', verbosity=0)
        befco = Empresa.objects.create(nombre='BEFCO', codigo='BEFCO')
        cls.obra = Obra.objects.create(empresa=befco, codigo='371', nombre='San Francisco', sistema_origen='iConstruye')
        cls.otra = Obra.objects.create(empresa=befco, codigo='374', nombre='Lira', sistema_origen='iConstruye')
        cls.novus = Usuario.objects.create_user('novus@x.cl', nombre='Nico', apellido='F', es_novus=True)
        cls.admin = Usuario.objects.create_user('admin@x.cl', nombre='Ana', apellido='O', rol=Rol.objects.get(codigo='administrador_obra'))
        cls.gerente = Usuario.objects.create_user('ger@x.cl', nombre='Gabriel', apellido='P', rol=Rol.objects.get(codigo='gerencia'))
        cls.ajeno = Usuario.objects.create_user('ajeno@x.cl', nombre='Otro', apellido='Q', rol=Rol.objects.get(codigo='administrador_obra'))
        MembresiaObra.objects.create(usuario=cls.admin, obra=cls.obra)
        MembresiaObra.objects.create(usuario=cls.gerente, obra=cls.obra)
        MembresiaObra.objects.create(usuario=cls.ajeno, obra=cls.otra)
        h = ct.hojas_base()
        enc = h['presupuesto'][0] + ['etapa', 'subetapa', 'partida', 'unidad_partida', 'cantidad_partida']
        h['presupuesto'] = (enc, [
            [5, '1', 'MAA064', 'Hormigón GN/21', 'm3', 1016.4, 1000, 1016400, 25, 500000, 'M.01', '02 Obra Gruesa', '02.04 Hormigones',
             '02.04.03 Hormigón G21 de Muros', 'm3', 968],
            [6, '2', 'MAF027', 'Aditivo hidrófugo', 'm3', 1016.4, 100, 101640, 2, 0, 'M.01', '02 Obra Gruesa', '02.04 Hormigones',
             '02.04.03 Hormigón G21 de Muros', 'm3', 968],
            [9, '3', 'MAA064', 'Hormigón GN/21', 'm3', 50, 1000, 50000, 1, 0, 'M.01', '02 Obra Gruesa', '02.04 Hormigones',
             '02.04.06 Radier', 'm3', 47]])
        h['adicionales'] = (['origen', 'fila', 'n_adicional', 'descripcion', 'cc', 'monto_pesos'], [['EP', 1, '7', 'Muro extra', 'M.01', 20000]])
        res = importar(ct.archivo(h), cls.obra, cls.novus)
        servicios_carga.publicar(res.carga, cls.novus)
        cls.m01 = Cuenta.objects.get(obra=cls.obra, cc='M.01')
        cls.url = f'/obras/{cls.obra.pk}/cuentas/M.01/'

    def guardar(self, usuario, lineas=None, monto=None, total=None, version=0, motivo=''):
        self.client.force_login(usuario)
        lineas = lineas or []
        if total is None:
            total = sum(li['cantidad']['valor'] * li['precio']['valor'] for li in lineas) if lineas else (monto or {}).get('valor', 0)
        for li in lineas:
            li.setdefault('total', li['cantidad']['valor'] * li['precio']['valor'])
        cuerpo = dict(version=version, motivo=motivo, total=total, monto=monto or {'valor': 0, 'formula': ''}, lineas=lineas)
        return self.client.post(self.url + 'guardar/', data=json.dumps(cuerpo), content_type='application/json')

    @staticmethod
    def li(cant, precio, fc='', fp='', desc='H30', sec='Comprado'):
        return dict(seccion=sec, descripcion=desc, unidad='m3', cantidad={'valor': cant, 'formula': fc}, precio={'valor': precio, 'formula': fp})

    def test_muestra_partidas_agrupadas_como_la_hojita(self):
        self.client.force_login(self.admin)
        r = self.client.get(self.url)
        self.assertContains(r, '02 Obra Gruesa', count=1)
        self.assertContains(r, '02.04.03 Hormigón G21 de Muros')
        self.assertContains(r, '968 m3')  # cantidad de la partida, no la del insumo (1.016,4)
        self.assertContains(r, '$1.118.040')  # partida: hormigón + aditivo
        self.assertContains(r, '$1.168.040')  # suma de partidas
        self.assertContains(r, 'Muro extra')
        self.assertContains(r, '$1.188.040')  # ppto + reajuste + adicionales
        self.assertContains(r, 'id="guardar"')
        self.assertContains(r, 'OC con saldo por recibir (1)')

    def test_permisos(self):
        self.client.force_login(self.gerente)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'id="guardar"')
        self.assertContains(r, 'Solo lectura')
        self.client.force_login(self.ajeno)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(f'/obras/{self.obra.pk}/cuentas/Z.99/').status_code, 404)
        r = self.guardar(self.gerente, [self.li(1, 100)])
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Proyeccion.objects.filter(cuenta=self.m01).exists())
        self.client.force_login(self.ajeno)
        self.assertEqual(self.client.post(self.url + 'guardar/', data='{}', content_type='application/json').status_code, 403)

    def test_guardar_hojita_con_calculos(self):
        r = self.guardar(self.admin, [self.li(1860, 1.94 * 41500, fc='=2351-491', fp='=1,94*41500'), self.li(2, 500, desc='Bombeo')],
                         motivo='reunión')
        self.assertEqual(r.status_code, 200, r.content)
        p = Proyeccion.objects.get(cuenta=self.m01)
        self.assertEqual(p.total, 1860 * (1.94 * 41500) + 1000)
        self.assertEqual(list(p.lineas.values_list('formula_cantidad', 'formula_precio')), [('=2351-491', '=1,94*41500'), ('', '')])
        self.assertEqual(p.cambios.get().motivo, 'reunión')
        r = self.client.get(self.url)
        self.assertContains(r, 'Proyección guardada')
        self.assertContains(r, '=1,94*41500')

    def test_no_guarda_si_la_pantalla_mostraba_otro_numero(self):
        # el total de una línea no coincide con cantidad × precio
        r = self.guardar(self.admin, [dict(self.li(10, 100), total=999)])
        self.assertEqual(r.status_code, 400)
        self.assertIn('Línea 1', r.json()['error'])
        # el total general no coincide
        self.assertEqual(self.guardar(self.admin, [self.li(10, 100)], total=1001).status_code, 400)
        # el cálculo da otra cosa que lo que mostraba la pantalla
        r = self.guardar(self.admin, [self.li(10, 100, fp='=2*60')])
        self.assertEqual(r.status_code, 400)
        self.assertIn('el cálculo =2*60 da', r.json()['error'])
        self.assertEqual(self.guardar(self.admin, [self.li(1, 100, fc='2**3')]).status_code, 400)
        self.assertFalse(Proyeccion.objects.filter(cuenta=self.m01).exists())

    def test_edicion_simultanea_y_monto_directo(self):
        self.assertEqual(self.guardar(self.admin, monto={'valor': 63174850, 'formula': '=58.174.850+5.000.000'}).status_code, 200)
        p = Proyeccion.objects.get(cuenta=self.m01)
        self.assertEqual((p.total, p.formula_monto, p.version), (63174850, '=58.174.850+5.000.000', 1))
        r = self.guardar(self.novus, monto={'valor': 5, 'formula': ''}, version=0)  # editaba la versión 0
        self.assertEqual(r.status_code, 400)
        self.assertIn('guardó esta proyección mientras la editabas', r.json()['error'])
        self.assertEqual(Proyeccion.objects.get(cuenta=self.m01).total, 63174850)

    def test_gastos_del_mes(self):
        self.client.force_login(self.admin)
        r = self.client.get(self.url)
        self.assertContains(r, 'gastos/?mes=2026-10')
        r = self.client.get(self.url + 'gastos/?mes=2026-10')
        self.assertContains(r, 'Total del mes')
        self.assertContains(r, '$15.000')
        self.assertEqual(self.client.get(self.url + 'gastos/?mes=xx').status_code, 404)

    def test_comentarios_solo_novus(self):
        self.client.force_login(self.admin)
        self.client.post(self.url + 'comentario/', {'accion': 'nuevo', 'texto': 'hola'})
        self.assertFalse(Comentario.objects.filter(cuenta=self.m01).exists())
        self.client.force_login(self.novus)
        r = self.client.post(self.url + 'comentario/', {'accion': 'nuevo', 'texto': 'Revisar hormigón del piso 8'}, follow=True)
        self.assertContains(r, 'Revisar hormigón del piso 8')
        c = Comentario.objects.get(cuenta=self.m01)
        self.client.post(self.url + 'comentario/', {'accion': 'editar', 'id': c.pk, 'texto': 'Revisado'})
        c.refresh_from_db()
        self.assertEqual((c.texto, c.versiones.count()), ('Revisado', 1))
        self.client.post(self.url + 'comentario/', {'accion': 'borrar', 'id': c.pk})
        self.assertNotContains(self.client.get(self.url), 'Revisado')

    def test_cuentas_enlaza_a_la_ficha(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(f'/obras/{self.obra.pk}/cuentas/'), f'href="/obras/{self.obra.pk}/cuentas/M.01/"')


@skipUnless(shutil.which('node'), 'sin Node: no se puede probar el evaluador de la pantalla')
class ParidadEvaluadorTest(TestCase):
    def test_pantalla_y_servidor_calculan_igual(self):
        from . import paridad_evaluar
        self.assertEqual(paridad_evaluar.diferencias(3000), [])


class CantidadPuInsumoTest(SimpleTestCase):
    def test_cantidad_es_presupuesto_sobre_pu(self):
        # LN: la cantidad del BASE es por unidad de partida; se usa presupuesto ÷ P.U.
        self.assertEqual(_cantidad_y_pu([(2880820, 15572, 'm2')]), dict(cantidad=185, unidad='m2', pu=15572))

    def test_precios_distintos_dan_promedio_ponderado(self):
        r = _cantidad_y_pu([(1000, 10, 'kg'), (3000, 20, 'KG ')])
        self.assertEqual(r['cantidad'], 250)
        self.assertEqual(r['pu'], 16)

    def test_sin_precio_o_unidades_distintas_queda_vacio(self):
        vacio = dict(cantidad=None, unidad='', pu=None)
        self.assertEqual(_cantidad_y_pu(None), vacio)
        self.assertEqual(_cantidad_y_pu([(1000, 0, 'kg')]), vacio)
        self.assertEqual(_cantidad_y_pu([(1000, 10, 'kg'), (1000, 10, 'm3')]), vacio)


class FactoresTest(SimpleTestCase):
    def v(self, **kw):
        base = dict(proyeccion=0.0, presupuesto=0.0, adicionales=0.0, reajuste=0.0, gastado=0.0, ganado=0.0)
        base.update(kw)
        return base

    def test_formulas_del_ccg(self):
        # CF = proyección / (presupuesto + adicionales), sin reajuste; FR = gastado / ganado; FD = FR / CF
        f = factores(self.v(proyeccion=110, presupuesto=90, adicionales=10, reajuste=50, gastado=60, ganado=50))
        self.assertAlmostEqual(f['cf'], 1.1)
        self.assertAlmostEqual(f['fr'], 1.2)
        self.assertAlmostEqual(f['fd'], 1.2 / 1.1)
        self.assertEqual(f['rojo'], {'fr', 'fd'})  # FR mayor que el CF; FD mayor que 1

    def test_cf_sobre_uno_no_es_rojo_si_rinde(self):
        f = factores(self.v(proyeccion=120, presupuesto=100, gastado=55, ganado=50))
        self.assertEqual(f['rojo'], set())  # CF 1,2 es normal; FR 1,1 < CF; FD < 1

    def test_sin_denominador(self):
        f = factores(self.v(proyeccion=10, gastado=5))
        self.assertEqual((f['cf'], f['fr'], f['fd'], f['rojo']), (None, None, None, set()))


class SerieGanGasTest(SimpleTestCase):
    """Gráfico GAN-GAS por mes: parte en el primer mes con avance; gastos anteriores solo en el acumulado; utilidades del
    cierre de cada mes, y del mes cerrado de la carga con los valores de hoy."""
    def setUp(self):
        from types import SimpleNamespace as N
        cierre = N(periodo=dt.date(2026, 9, 1), resultado=-5e6, utilidad_empresa=None)
        self.obra = N(cierres=N(filter=lambda **kw: [cierre]))
        self.f = N(res=N(mes_cerrado=dt.date(2026, 10, 1), resultado_obra=-8e6, utilidad_empresa=90e6))
        self.meses = [(dt.date(2026, 7, 1), 0, 3e6), (dt.date(2026, 8, 1), 0, 1e6),
                      (dt.date(2026, 9, 1), 20e6, 15e6), (dt.date(2026, 10, 1), 30e6, 25e6)]

    def test_parte_en_el_primer_avance_y_acumula_gastos_previos(self):
        serie, previo = serie_gangas(self.obra, self.f, self.meses)
        self.assertEqual(previo, 4e6)
        self.assertEqual([p.mes.month for p in serie], [9, 10])
        self.assertEqual([p.acumulado for p in serie], [1e6, 6e6])  # −4 + 5, + 5: igual al GAN-GAS del Excel

    def test_utilidades_por_cierre(self):
        serie, _ = serie_gangas(self.obra, self.f, self.meses)
        self.assertEqual((serie[0].utilidad_obra, serie[0].utilidad_empresa), (-5e6, None))  # cierre histórico
        self.assertEqual((serie[1].utilidad_obra, serie[1].utilidad_empresa), (-8e6, 90e6))  # mes cerrado de la carga

    def test_sin_ganado_muestra_todos(self):
        serie, previo = serie_gangas(self.obra, self.f, [(m, 0, s) for m, _, s in self.meses])
        self.assertEqual((len(serie), previo), (4, 0))

    def test_seguimiento_un_punto_por_cierre_y_linea_de_empresa_configurable(self):
        serie, _ = serie_gangas(self.obra, self.f, self.meses)
        from html import unescape
        lineas = lambda h: [f[0] for f in json.loads(unescape(h.split('data-puntos="')[1].split('"')[0]))[0]['filas']]  # noqa: E731
        con = graficos.seguimiento_utilidades(serie, 'ACME')
        self.assertEqual(lineas(con), ['Utilidad de obra', 'Utilidad ACME', 'GAN − GAS acumulado'])
        self.assertEqual(con.count('text-anchor="middle"'), 2)  # un punto por mes con utilidad (cierre o mes en curso)
        self.assertEqual(lineas(graficos.seguimiento_utilidades(serie, None)), ['Utilidad de obra', 'GAN − GAS acumulado'])
        self.assertEqual(graficos.seguimiento_utilidades([p for p in serie if False]), '')


class UtilidadHistoricaTest(SimpleTestCase):
    """Utilidad de la empresa de los cierres anteriores, desde la hoja Datos del CCG (filas buscadas por nombre)."""
    def test_lee_por_etiqueta(self):
        from proyecciones.management.commands.cargar_utilidad_empresa import leer_utilidades
        filas = [[None] * 6,
                 [None, None, '2026-07', '2026-08', dt.datetime(2026, 9, 1), None],
                 [None, 'UT Obra', 0, -150e6, -83e6, None],
                 [None, 'UT Befco', None, 1016e6, 942e6, None]]
        self.assertEqual(leer_utilidades(filas), {dt.date(2026, 8, 1): (-150e6, 1016e6), dt.date(2026, 9, 1): (-83e6, 942e6)})
        with self.assertRaises(ValueError):
            leer_utilidades(filas[:3])


class TraspasoHojitaTest(SimpleTestCase):
    def test_junta_el_mismo_insumo_y_suma_el_presupuesto(self):
        ins = lambda d, u, q, pu: dict(descripcion=d, unidad=u, cantidad=q, pu=pu, presupuesto=(q or 0) * (pu or 0) if pu else 500, detalle=[])  # noqa: E731
        p1 = Partida('E', 'S', 'Muro', 'm3', 10, insumos=[ins('Hormigón', 'm3', 10, 90000), ins('Flete', '', None, None)])
        p2 = Partida('E', 'S', 'Losa', 'm3', 5, insumos=[ins('Hormigón', 'm3', 5, 90000), ins('Hormigón', 'm3', 2, 95000)])
        out = insumos_para_hojita([p1, p2])
        self.assertEqual([(x['descripcion'], x['cantidad'], x['precio_unitario']) for x in out],
                         [('Hormigón', 15, 90000), ('Flete', 1, 500), ('Hormigón', 2, 95000)])
        self.assertEqual(sum(x['cantidad'] * x['precio_unitario'] for x in out), 15 * 90000 + 500 + 2 * 95000)

    def test_cuentas_de_mano_de_obra(self):
        self.assertTrue(es_mano_de_obra('O.07.01.01'))
        self.assertTrue(es_mano_de_obra('6010'))
        self.assertFalse(es_mano_de_obra('M.03.02.01'))
        self.assertFalse(es_mano_de_obra('2050'))

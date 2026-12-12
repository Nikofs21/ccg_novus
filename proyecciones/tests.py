"""Proyecciones, historial, cierres, comentarios y carga inicial, con datos chicos armados en el test.
La carga inicial con archivos reales está en tests_reales.py."""
import datetime as dt

from django.core.management import call_command
from django.conf import settings
from django.test import TestCase, override_settings

from acceso.models import MembresiaObra, Rol, Usuario
from cargas import servicios as servicios_carga
from cargas import tests as ct
from cargas.importador import importar
from obras.models import Cuenta, Empresa, Obra

from . import servicios as s
from .carga_inicial import importar_carga_inicial
from .models import CambioProyeccion, Cierre, Comentario

D = dt.datetime


class Base(TestCase):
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
        res = importar(ct.archivo(ct.hojas_base()), cls.obra, cls.novus)
        servicios_carga.publicar(res.carga, cls.novus)  # crea el catálogo: M.01 y M.02
        cls.m01 = Cuenta.objects.get(obra=cls.obra, cc='M.01')
        cls.m02 = Cuenta.objects.get(obra=cls.obra, cc='M.02')

    def linea(self, cantidad, precio, descripcion='x'):
        return dict(seccion='Detalle', descripcion=descripcion, unidad='m3', cantidad=cantidad, precio_unitario=precio)


class ProyeccionTest(Base):
    def test_monto_directo_guardado_por_la_obra(self):
        p = s.guardar_proyeccion(self.m01, self.admin, 50000, [], version=0, motivo='ajuste de fierro')
        self.assertEqual((p.total, p.version), (50000, 1))
        c = p.cambios.get()
        self.assertEqual((c.origen, c.rol, c.total_anterior, c.total_nuevo, c.motivo),
                         (CambioProyeccion.Origen.ENTRE_REUNIONES, 'Administrador de obra', 0, 50000, 'ajuste de fierro'))

    def test_con_lineas_la_proyeccion_es_la_suma_de_las_lineas(self):
        p = s.guardar_proyeccion(self.m01, self.novus, 99999, [self.linea(10, 1000), self.linea(2, 500)], version=0)
        self.assertEqual(p.total, 11000)
        self.assertEqual(p.monto_directo, 99999)  # se conserva, pero manda la hojita
        c = p.cambios.get()
        self.assertEqual(c.origen, CambioProyeccion.Origen.EN_REUNION)
        self.assertEqual(len(c.lineas_despues), 2)
        p = s.guardar_proyeccion(self.m01, self.novus, 99999, [], version=1)  # sin líneas vuelve al monto directo
        self.assertEqual(p.total, 99999)
        self.assertEqual(len(p.cambios.first().lineas_antes), 2)
        self.assertEqual(s.vigentes(self.obra), {'M.01': 99999})

    def test_sin_permiso_no_guarda(self):
        for u in (self.gerente, self.ajeno):
            with self.assertRaises(s.ErrorProyeccion):
                s.guardar_proyeccion(self.m01, u, 1, [], version=0)

    def test_edicion_simultanea_no_pisa(self):
        s.guardar_proyeccion(self.m01, self.admin, 100, [], version=0)
        with self.assertRaises(s.ErrorProyeccion) as e:
            s.guardar_proyeccion(self.m01, self.novus, 200, [], version=0)
        self.assertIn('Ana O guardó esta proyección', str(e.exception))

    def test_guardar_sin_cambios_no_deja_historial(self):
        p = s.guardar_proyeccion(self.m01, self.admin, 100, [], version=0)
        s.guardar_proyeccion(self.m01, self.admin, 100, [], version=p.version)
        self.assertEqual(p.cambios.count(), 1)

    def test_dejar_dinero_para_comprar_en_cero(self):
        # comprometido de M.01 en la carga base: gastos 15.000 + OC por recibir 5.000
        p = s.dejar_dinero_para_comprar_en_cero(self.m01, self.admin, version=0)
        self.assertEqual(p.total, 20000)
        p = s.guardar_proyeccion(self.m01, self.admin, 0, [self.linea(1, 12000)], version=p.version)
        p = s.dejar_dinero_para_comprar_en_cero(self.m01, self.admin, version=p.version)
        self.assertEqual(p.total, 20000)
        self.assertEqual([li.precio_unitario for li in p.lineas.all()], [12000, 8000])
        p = s.dejar_dinero_para_comprar_en_cero(self.m01, self.admin, version=p.version)  # no duplica el ajuste
        self.assertEqual(p.lineas.count(), 2)


class CierreTest(Base):
    def test_cerrar_guarda_indicadores_y_lineas(self):
        s.guardar_proyeccion(self.m01, self.admin, 0, [self.linea(1, 30000)], version=0)
        cierre = s.cerrar_periodo(self.obra, dt.date(2026, 11, 15), self.novus)
        self.assertEqual(cierre.periodo, dt.date(2026, 11, 1))
        m01 = cierre.cuentas.get(cc='M.01')
        self.assertEqual((m01.comprometido, m01.proyeccion, m01.dinero_para_comprar), (20000, 30000, 10000))
        self.assertEqual(m01.lineas[0]['precio_unitario'], 30000)
        self.assertEqual(cierre.cuentas.count(), 2)

    def test_un_cierre_por_mes_y_anular_para_volver_a_cerrar(self):
        cierre = s.cerrar_periodo(self.obra, dt.date(2026, 11, 1), self.novus)
        with self.assertRaises(s.ErrorProyeccion):
            s.cerrar_periodo(self.obra, dt.date(2026, 11, 20), self.novus)
        with self.assertRaises(s.ErrorProyeccion):
            s.anular_cierre(cierre, self.novus, '')
        s.anular_cierre(cierre, self.novus, 'se cerró antes de la reunión')
        s.cerrar_periodo(self.obra, dt.date(2026, 11, 1), self.novus)
        self.assertEqual(self.obra.cierres.filter(estado=Cierre.Estado.VIGENTE).count(), 1)

    def test_solo_novus_cierra(self):
        with self.assertRaises(s.ErrorProyeccion):
            s.cerrar_periodo(self.obra, dt.date(2026, 11, 1), self.admin)


class ConceptosTest(Base):
    def test_formula_como_en_excel(self):
        for texto, monto in (('412499195', 412499195), ('=1500000000*0.02', 30000000), ('1.200.000*3%', 36000), ('=(10+5)/3', 5),
                             ('-3.603.390', -3603390), ('1,5', 1.5), ('', 0)):
            self.assertAlmostEqual(s.evaluar_formula(texto), monto, msg=texto)
        for malo in ('=A1*2', '__import__("os")', '2**10'):
            with self.assertRaises(s.ErrorProyeccion):
                s.evaluar_formula(malo)

    def test_conceptos_con_historial_y_resultado_final(self):
        c = s.guardar_concepto(self.obra, self.novus, 'Estimación reajuste', '=1000000*0.5')
        s.guardar_concepto(self.obra, self.novus, 'Estimación reajuste', '=1000000*0.6', concepto=c, motivo='nuevo IPC')
        c.refresh_from_db()
        self.assertEqual(c.monto, 600000)
        self.assertEqual([x.monto_nuevo for x in c.cambios.order_by('fecha', 'id')], [500000, 600000])
        with self.assertRaises(s.ErrorProyeccion):
            s.guardar_concepto(self.obra, self.admin, 'x', '1')
        cierre = s.cerrar_periodo(self.obra, dt.date(2026, 11, 1), self.novus)
        # sin proyecciones: resultado = venta (presupuesto 1.000.000) − 0; + concepto 600.000
        self.assertEqual((cierre.venta, cierre.resultado, cierre.resultado_final), (1000000, 1000000, 1600000))
        self.assertEqual(cierre.conceptos, [dict(nombre='Estimación reajuste', formula='=1000000*0.6', monto=600000)])
        s.quitar_concepto(c, self.novus, 'ya no aplica')
        self.assertEqual(s.conceptos_vigentes(self.obra), [])


class ComentarioTest(Base):
    def test_comentario_de_obra_por_mes(self):
        c = s.comentar_obra(self.obra, dt.date(2026, 11, 20), self.novus, 'Posible multa no considerada')
        self.assertEqual((c.cuenta, c.periodo), (None, dt.date(2026, 11, 1)))
        with self.assertRaises(s.ErrorProyeccion):
            s.comentar_obra(self.obra, dt.date(2026, 11, 1), self.admin, 'hola')

    def test_editar_guarda_version_y_borrar_oculta(self):
        c = s.comentar(self.m01, self.novus, 'Revisar OC de hormigón')
        s.editar_comentario(c, self.novus, 'Revisar OC de hormigón con la obra')
        self.assertEqual(c.versiones.get().texto, 'Revisar OC de hormigón')
        s.borrar_comentario(c, self.novus)
        c.refresh_from_db()
        self.assertTrue(c.borrado)
        self.assertEqual(Comentario.objects.filter(cuenta=self.m01, borrado=False).count(), 0)

    def test_solo_novus_comenta(self):
        with self.assertRaises(s.ErrorProyeccion):
            s.comentar(self.m01, self.admin, 'hola')


def archivo_inicial(historicas, lineas, resumen=None, comentarios=None):
    hojas = {
        'proyecciones_historicas': (['cc', 'periodo', 'proyeccion', 'vigente'], historicas),
        'proyeccion_lineas': (['cc', 'origen', 'seccion', 'descripcion', 'unidad', 'cantidad', 'precio_unitario', 'total', 'formula_excel'],
                              lineas),
    }
    if resumen is not None:
        hojas['resumen_mensual'] = (['periodo', 'orden', 'concepto', 'tipo', 'monto', 'formula'], resumen)
        hojas['comentarios_obra'] = (['periodo', 'texto'], comentarios or [])
    return ct.archivo(hojas)


HISTORICAS = [['M.01', D(2026, 11, 1), 30000, 'sí'], ['M.01', D(2026, 10, 1), 28000, ''], ['M.01', D(2026, 9, 1), 25000, ''],
              ['M.02', D(2026, 11, 1), 4000, 'sí'], ['M.02', D(2026, 10, 1), 4000, '']]
LINEAS = [['M.01', 'hoja M.01', 'Hormigón', 'H30', 'm3', 10, 2500, 25000, None],
          ['M.01', 'hoja M.01', 'Hormigón', 'Bombeo', 'gl', 1, 5000, 5000, None],
          ['M.02', 'suma escrita en CCG', 'Detalle', None, 'gl', 1, 3000, 3000, None],
          ['M.02', 'suma escrita en CCG', 'Detalle', None, 'gl', 1, 1000, 1000, None]]


@override_settings(STORAGES={**settings.STORAGES, 'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class AdminTest(Base):  # sin collectstatic en los tests
    def test_las_fichas_del_admin_abren(self):
        s.guardar_proyeccion(self.m01, self.novus, 0, [self.linea(1, 100)], version=0)
        cierre = s.cerrar_periodo(self.obra, dt.date(2026, 11, 1), self.novus)
        c = s.comentar(self.m01, self.novus, 'uno')
        s.editar_comentario(c, self.novus, 'dos')
        concepto = s.guardar_concepto(self.obra, self.novus, 'Reajuste', '100')
        su = Usuario.objects.create_superuser('su@x.cl', nombre='S', apellido='U')
        self.client.force_login(su)
        from cargas.models import Carga
        for url in (f'/admin/proyecciones/proyeccion/{self.m01.proyeccion.pk}/change/', f'/admin/proyecciones/cierre/{cierre.pk}/change/',
                    f'/admin/proyecciones/comentario/{c.pk}/change/', f'/admin/cargas/carga/{Carga.objects.first().pk}/change/',
                    f'/admin/proyecciones/conceptoresultado/{concepto.pk}/change/',
                    '/admin/proyecciones/proyeccion/', '/admin/cargas/gasto/'):
            self.assertEqual(self.client.get(url).status_code, 200, url)


class CargaInicialTest(Base):
    def test_crea_proyecciones_y_cierres_historicos(self):
        res = importar_carga_inicial(archivo_inicial(HISTORICAS, LINEAS), self.obra, self.novus)
        self.assertFalse(res.bloqueada, res.validaciones)
        self.assertEqual(s.vigentes(self.obra), {'M.01': 30000, 'M.02': 4000})
        p1, p2 = self.m01.proyeccion, self.m02.proyeccion
        self.assertEqual((p1.lineas.count(), p2.lineas.count(), p2.monto_directo), (2, 0, 4000))
        self.assertEqual(p1.cambios.get().origen, CambioProyeccion.Origen.CARGA_INICIAL)
        self.assertIn('suma escrita en la celda: =3000+1000', p2.cambios.get().motivo)  # suma escrita -> monto directo
        cierres = self.obra.cierres.filter(historico=True).order_by('periodo')
        self.assertEqual([c.periodo for c in cierres], [dt.date(2026, 9, 1), dt.date(2026, 10, 1)])
        self.assertEqual(cierres[1].cuentas.get(cc='M.01').proyeccion, 28000)
        self.assertIsNone(cierres[1].cuentas.get(cc='M.01').comprometido)
        # una sola vez
        self.assertIn('una sola vez', ' '.join(t for _, _, t in importar_carga_inicial(
            archivo_inicial(HISTORICAS, LINEAS), self.obra, self.novus).validaciones))

    def test_resumen_mensual_y_comentarios_de_obra(self):
        # venta de la web = 1.000.000 (presupuesto); proyección vigente 34.000 -> resultado 966.000
        resumen = [[D(2026, 10, 1), 1, 'Venta', 'venta', 1000000, None], [D(2026, 10, 1), 2, 'Gastos', 'gastos', 32000, None],
                   [D(2026, 10, 1), 3, 'Resultado', 'resultado', 968000, None], [D(2026, 10, 1), 4, 'Reajuste', 'otro', 5000, None],
                   [D(2026, 10, 1), 5, 'Resultado Final', 'resultado_final', 973000, None],
                   [D(2026, 11, 1), 1, 'Venta', 'venta', 1010000, None], [D(2026, 11, 1), 2, 'Gastos', 'gastos', 34000, None],
                   [D(2026, 11, 1), 3, 'Resultado', 'resultado', 976000, None],
                   [D(2026, 11, 1), 4, 'Estimación reajuste', 'otro', 6000, '3000*2'],  # sin "=" (si no, Excel lo toma como fórmula)
                   [D(2026, 11, 1), 5, 'Resultado Final', 'resultado_final', 982000, None]]
        res = importar_carga_inicial(archivo_inicial(HISTORICAS, LINEAS, resumen, [[D(2026, 11, 1), 'Posible multa']]), self.obra, self.novus)
        self.assertFalse(res.bloqueada, res.validaciones)
        oct_ = self.obra.cierres.get(periodo=dt.date(2026, 10, 1))
        self.assertEqual((oct_.resultado_final, oct_.conceptos[0]['nombre']), (973000, 'Reajuste'))
        conceptos = {c.nombre: (c.formula, c.monto) for c in self.obra.conceptos_resultado.all()}
        self.assertEqual(conceptos['Estimación reajuste'], ('=3000*2', 6000))
        self.assertEqual(conceptos['Diferencia de venta con el RESUMEN'][1], 10000)  # el RESUMEN suma algo que la web no
        self.assertTrue(Comentario.objects.filter(obra=self.obra, cuenta=None, periodo=dt.date(2026, 11, 1), texto='Posible multa').exists())

    def test_bloquea_si_no_cuadra_o_la_cuenta_no_existe(self):
        lineas = [li[:] for li in LINEAS]
        lineas[0][6] = 2000
        res = importar_carga_inicial(archivo_inicial(HISTORICAS, lineas), self.obra, self.novus)
        self.assertIn('no suma la proyección vigente', ' '.join(t for _, _, t in res.validaciones))
        res = importar_carga_inicial(archivo_inicial(HISTORICAS + [['Z.99', D(2026, 11, 1), 1, 'sí']], LINEAS), self.obra, self.novus)
        self.assertIn('no existen en la obra: Z.99', ' '.join(t for _, _, t in res.validaciones))

    def test_bloquea_sin_carga_publicada(self):
        res = importar_carga_inicial(archivo_inicial(HISTORICAS, LINEAS), self.otra, self.novus)
        self.assertIn('no tiene una carga publicada', ' '.join(t for _, _, t in res.validaciones))

    def test_aviso_si_una_cuenta_con_proyeccion_deja_de_venir(self):
        importar_carga_inicial(archivo_inicial(HISTORICAS, LINEAS), self.obra, self.novus)
        h = ct.hojas_base(fecha_corte=D(2026, 11, 27))
        h['cuentas'] = (['cc', 'nombre', 'familia'], [['M.01', 'Hormigón', 'Materiales']])  # M.02 deja de venir
        h['sc_lineas'] = (h['sc_lineas'][0], [])
        h['inventario'] = (h['inventario'][0], [])
        res = importar(ct.archivo(h), self.obra, self.novus)
        self.assertIn('cuentas con proyección que no vienen en esta carga (la proyección se mantiene): M.02 $4.000',
                      ' '.join(t for _, _, t in res.validaciones))


class FormulasTest(Base):
    """Cantidad, precio y monto directo escritos como cálculo, igual que en el Excel. El valor lo calcula el servidor."""

    def test_numeros_como_se_escriben_en_chile(self):
        for texto, valor in (('1.860', 1860), ('1.860,5', 1860.5), ('2,24', 2.24), ('2.24', 2.24), ('08', 8), ('=2,24*41000', 2.24 * 41000),
                             ('=(8*7,1*1,6)*1,4', (8 * 7.1 * 1.6) * 1.4), ('50%*1.000', 500), ('-5', -5), ('', 0)):
            self.assertEqual(s.evaluar_formula(texto), valor, texto)
        for malo in ('1,234,5', '2**3', '2//3', '1/0', '2(3)', 'abc', '1e5', '12,', '=5%%'):
            with self.assertRaises(s.ErrorProyeccion, msg=malo):
                s.evaluar_formula(malo)

    def test_que_es_un_calculo(self):
        self.assertEqual([s.es_calculo(x) for x in ('1.860', '-5', '=1500', '=2,24*41000', '2351-491', '5%')],
                         [False, False, False, True, True, True])
        self.assertEqual(s.valor_y_formula('2,24*41000'), (2.24 * 41000, '=2,24*41000'))
        self.assertEqual(s.valor_y_formula('1.860'), (1860, ''))

    def test_lineas_con_calculo(self):
        li = dict(self.linea(999, 999), formula_cantidad='2351-491', formula_precio='=1,94*41500')
        p = s.guardar_proyeccion(self.m01, self.admin, 0, [li], version=0)
        g = p.lineas.get()
        # el valor sale del cálculo, no del número que venía
        self.assertEqual((g.cantidad, g.precio_unitario, g.formula_cantidad, g.formula_precio), (1860, 1.94 * 41500, '=2351-491', '=1,94*41500'))
        self.assertEqual(p.total, 1860 * (1.94 * 41500))
        self.assertEqual(p.cambios.get().lineas_despues[0]['formula_precio'], '=1,94*41500')
        with self.assertRaises(s.ErrorProyeccion):
            s.guardar_proyeccion(self.m01, self.admin, 0, [dict(li, formula_cantidad='2**3')], version=p.version)

    def test_monto_directo_con_calculo(self):
        p = s.guardar_proyeccion(self.m02, self.admin, 1, [], version=0, formula_monto='58.174.850+5.000.000')
        self.assertEqual((p.total, p.formula_monto), (63174850, '=58.174.850+5.000.000'))
        p = s.guardar_proyeccion(self.m02, self.admin, 63174850, [], version=p.version)  # mismo monto, sin cálculo: es un cambio
        self.assertEqual(p.formula_monto, '')
        c = p.cambios.first()
        self.assertEqual((c.formula_monto_anterior, c.formula_monto_nuevo), ('=58.174.850+5.000.000', ''))

    def test_carga_inicial_trae_los_calculos_que_calzan(self):
        from .carga_inicial import _formula_que_calza, _suma_como_formula
        descartadas = []
        self.assertEqual(_formula_que_calza('1,94*41500', 80510.0, 'x', descartadas), '=1,94*41500')
        self.assertEqual(_formula_que_calza('1,94*41500', 80511.0, 'y', descartadas), '')
        self.assertEqual(descartadas, ['y (=1,94*41500)'])
        self.assertEqual(_suma_como_formula([58174850, 5000000.5, -20]), '58174850+5000000,5-20')
        hojas = {
            'proyecciones_historicas': (['cc', 'periodo', 'proyeccion', 'vigente'], [['M.01', D(2026, 11, 1), 30000, 'sí'],
                                                                                    ['M.02', D(2026, 11, 1), 4000.5, 'sí']]),
            'proyeccion_lineas': (['cc', 'origen', 'seccion', 'descripcion', 'unidad', 'cantidad', 'precio_unitario', 'total',
                                   'formula_excel', 'formula_cantidad', 'formula_precio'],
                                  [['M.01', 'hoja M.01', 'Hormigón', 'H30', 'm3', 10, 2500, 25000, None, '4+6', '2,5*1000'],
                                   ['M.01', 'hoja M.01', 'Hormigón', 'Bombeo', 'gl', 1, 5000, 5000, None, None, '5000*2'],  # no calza
                                   ['M.02', 'suma escrita en CCG', 'Detalle', None, 'gl', 1, 3000, 3000, None, None, None],
                                   ['M.02', 'suma escrita en CCG', 'Detalle', None, 'gl', 1, 1000.5, 1000.5, None, None, None]]),
        }
        res = importar_carga_inicial(ct.archivo(hojas), self.obra, self.novus)
        self.assertFalse(res.bloqueada, res.validaciones)
        self.assertIn('1 cálculos que no dan el valor de la celda', ' '.join(t for _, _, t in res.validaciones))
        h30, bombeo = self.m01.proyeccion.lineas.all()
        self.assertEqual((h30.formula_cantidad, h30.formula_precio, bombeo.formula_precio, bombeo.precio_unitario),
                         ('=4+6', '=2,5*1000', '', 5000))
        p2 = self.m02.proyeccion
        self.assertEqual((p2.monto_directo, p2.formula_monto), (4000.5, '=3000+1000,5'))
        self.assertEqual(s.vigentes(self.obra), {'M.01': 30000, 'M.02': 4000.5})
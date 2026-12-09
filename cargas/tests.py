"""Tests del importador y de las acciones sobre cargas, con archivos chicos armados en el mismo test.
Las pruebas con cargas reales están en tests_reales.py."""
import datetime as dt
import io

import openpyxl
from django.test import TestCase, override_settings

from acceso.models import Usuario
from obras.models import Cuenta, Empresa, Obra

from . import servicios
from .importador import importar
from .models import Carga, Gasto

D = dt.datetime
COLS_GASTO = ['fila_ccg', 'corr', 'comp', 'fecha_emision', 'documento', 'codigo', 'articulo', 'glosa', 'unidad', 'cantidad', 'rut',
              'proveedor', 'oc', 'factura', 'origen', 'monto', 'periodo', 'cc']


def gasto(corr, monto, cc='M.01', periodo=D(2026, 10, 1), **kw):
    d = dict(fila_ccg=int(corr) + 2 if str(corr).isdigit() else 0, corr=str(corr), fecha_emision=periodo, documento=f'F{corr}',
             rut='1-9', proveedor='Proveedor', oc='371-1', origen='OC', monto=monto, periodo=periodo, cc=cc)
    d.update(kw)
    return [d.get(c) for c in COLS_GASTO]


def hojas_base(fecha_corte=D(2026, 11, 9), gastos=None, codigo='371'):
    return {
        'obra': (['version_formato', 'codigo_obra', 'nombre_obra', 'empresa', 'fecha_corte', 'sistema_origen', 'mes_cerrado', 'primer_mes',
                  'reajuste_metodo'],
                 [['1.0', codigo, 'San Francisco', 'BEFCO', fecha_corte, 'iConstruye', D(2026, 10, 1), D(2025, 4, 1), 'sin reajuste']]),
        'cuentas': (['cc', 'nombre', 'familia'], [['M.01', 'Hormigón', 'Materiales'], ['M.02', 'Fierro', 'Materiales']]),
        'presupuesto': (['fila_base', 'corr_partida', 'codigo', 'descripcion', 'unidad', 'cantidad', 'precio_unitario', 'presupuesto',
                         'presupuesto_uf', 'ganado', 'cc'], [[5, '1', 'A1', 'Hormigón', 'm3', 10, 100000, 1000000, 25, 500000, 'M.01']]),
        'avance': (['corr_partida', 'fila_base', 'periodo', 'avance_acumulado'], [['1', 5, D(2026, 10, 1), 0.5]]),
        'ep_obra': ([], []),
        'adicionales': ([], []),
        'gastos': (COLS_GASTO, gastos if gastos is not None else [gasto(i, 1000 * i) for i in range(1, 6)]),
        'oc_lineas': (['oc', 'linea_oc', 'monto_por_recibir', 'cc', 'clave_linea'], [['371-1', '1', 5000, 'M.01', '371-1|1']]),
        'sc_lineas': (['nro_sc', 'n_linea', 'cc_iconstruye', 'saldo_pesos', 'cc'], [['10', '1', 'X', 2000, 'M.02']]),
        'inventario': (['bodega', 'codigo', 'stock_valorizado', 'cc'], [['B1', 'C1', 300, 'M.02']]),
        'ajustes': (['cc', 'campo', 'periodo', 'monto', 'motivo', 'evidencia'], []),
        'validaciones': (['nivel', 'hoja', 'detalle'], [['info', 'gastos', 'mensaje del generador']]),
    }


def archivo(hojas):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for nombre, (enc, filas) in hojas.items():
        ws = wb.create_sheet(nombre)
        if enc:
            ws.append(enc)
        for f in filas:
            ws.append(f)
    b = io.BytesIO()
    wb.save(b)
    b.seek(0)
    return b


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.befco = Empresa.objects.create(nombre='BEFCO', codigo='BEFCO')
        cls.obra = Obra.objects.create(empresa=cls.befco, codigo='371', nombre='San Francisco', sistema_origen='iConstruye')
        cls.novus = Usuario.objects.create_user('novus@x.cl', nombre='N', apellido='F', es_novus=True)
        cls.cliente = Usuario.objects.create_user('cliente@x.cl', nombre='C', apellido='L')

    def subir(self, hojas=None, **kw):
        return importar(archivo(hojas or hojas_base(**kw)), self.obra, self.novus, 'prueba.xlsx')

    def subir_y_publicar(self, hojas=None, **kw):
        res = self.subir(hojas, **kw)
        self.assertFalse(res.bloqueada, res.validaciones)
        return servicios.publicar(res.carga, self.novus)

    def detalles(self, res, nivel):
        return ' | '.join(t for n, _, t in res.validaciones if n == nivel)


class ImportarTest(Base):
    def test_carga_valida_queda_en_borrador(self):
        res = self.subir()
        self.assertFalse(res.bloqueada, res.validaciones)
        c = res.carga
        self.assertEqual(c.estado, Carga.Estado.BORRADOR)
        self.assertEqual(c.fecha_corte, dt.date(2026, 11, 9))
        self.assertEqual(c.gasto_set.count(), 5)
        self.assertEqual(c.cuentacarga_set.count(), 2)
        self.assertEqual(c.lineaoc_set.get().monto_por_recibir, 5000)
        self.assertTrue(c.validaciones.filter(origen='generador', detalle='mensaje del generador').exists())
        self.assertFalse(Cuenta.objects.filter(obra=self.obra).exists(), 'el catálogo solo se toca al publicar')

    def test_bloquea_version_distinta(self):
        h = hojas_base()
        h['obra'][1][0][0] = '0.1'
        res = self.subir(h)
        self.assertTrue(res.bloqueada)
        self.assertIn('versión de formato', self.detalles(res, 'bloquea'))

    def test_bloquea_si_falta_una_hoja_o_columna(self):
        h = hojas_base()
        del h['inventario']
        self.assertIn('falta la hoja "inventario"', self.detalles(self.subir(h), 'bloquea'))
        h = hojas_base()
        enc, filas = h['gastos']
        i = enc.index('monto')
        h['gastos'] = ([c for c in enc if c != 'monto'], [f[:i] + f[i + 1:] for f in filas])
        self.assertIn('faltan columnas obligatorias: monto', self.detalles(self.subir(h), 'bloquea'))

    def test_bloquea_si_el_archivo_es_de_otra_obra(self):
        res = self.subir(codigo='374')
        self.assertIn('es de la obra "374"', self.detalles(res, 'bloquea'))

    def test_bloquea_valores_que_no_son_numero(self):
        res = self.subir(gastos=[gasto(1, 'mil')])
        self.assertIn('columna "monto": se esperaba número', self.detalles(res, 'bloquea'))

    def test_bloquea_correlativo_vacio_o_repetido_con_otra_linea(self):
        self.assertIn('sin correlativo', self.detalles(self.subir(gastos=[gasto('', 100)]), 'bloquea'))
        res = self.subir(gastos=[gasto(1, 100), gasto(1, 200)])
        self.assertIn('correlativos repetidos con líneas distintas', self.detalles(res, 'bloquea'))

    def test_correlativo_repetido_identico_es_aviso(self):
        res = self.subir(gastos=[gasto(1, 100), gasto(1, 100), gasto(2, 50)])
        self.assertFalse(res.bloqueada)
        self.assertIn('línea idéntica', self.detalles(res, 'aviso'))
        self.assertEqual(res.carga.gasto_set.count(), 3)

    def test_cuenta_inexistente_es_aviso_y_en_cero_es_info(self):
        res = self.subir(gastos=[gasto(1, 100, cc='Z.99'), gasto(2, 0, cc='-')])
        self.assertIn('cuenta "Z.99"', self.detalles(res, 'aviso'))
        self.assertIn('cuenta "-"', self.detalles(res, 'info'))

    def test_bloquea_ajuste_de_campo_desconocido(self):
        h = hojas_base()
        h['ajustes'][1].append(['M.01', 'inventado', None, 10, None, None])
        self.assertIn('campos de ajuste desconocidos', self.detalles(self.subir(h), 'bloquea'))

    def test_bloquea_clave_de_sc_repetida(self):
        h = hojas_base()
        h['sc_lineas'][1].append(['10', '1', 'X', 500, 'M.02'])
        self.assertIn('claves de SC repetidas', self.detalles(self.subir(h), 'bloquea'))

    def test_avisa_sistema_de_origen_y_mes_cerrado_posterior(self):
        h = hojas_base()
        h['obra'][1][0][5] = 'SAP'
        h['obra'][1][0][6] = D(2027, 4, 1)
        avisos = self.detalles(self.subir(h), 'aviso')
        self.assertIn('sistema de origen "SAP"', avisos)
        self.assertIn('mes cerrado (04-2027) es posterior', avisos)


class PublicarTest(Base):
    def test_publicar_reemplaza_la_anterior_y_actualiza_catalogo(self):
        primera = self.subir_y_publicar()
        self.assertEqual(primera.estado, Carga.Estado.PUBLICADA)
        self.assertEqual(list(Cuenta.objects.filter(obra=self.obra).values_list('cc', 'orden', 'activa')),
                         [('M.01', 1, True), ('M.02', 2, True)])
        h = hojas_base(fecha_corte=D(2026, 11, 27))
        h['cuentas'] = (['cc', 'nombre', 'familia'], [['M.01', 'Hormigón premezclado', 'Materiales'], ['M.03', 'Moldaje', 'Materiales']])
        res = self.subir(h)
        self.assertIn('cuentas de la obra no vienen en esta carga: M.02', self.detalles(res, 'aviso'))
        servicios.publicar(res.carga, self.novus)
        primera.refresh_from_db()
        self.assertEqual(primera.estado, Carga.Estado.REEMPLAZADA)
        cat = {c.cc: c for c in Cuenta.objects.filter(obra=self.obra)}
        self.assertEqual(cat['M.01'].nombre, 'Hormigón premezclado')
        self.assertFalse(cat['M.02'].activa)
        self.assertTrue(cat['M.03'].activa)

    def test_solo_novus_publica(self):
        res = self.subir()
        with self.assertRaises(servicios.ErrorCarga):
            servicios.publicar(res.carga, self.cliente)

    def test_bloquea_fecha_igual_o_anterior_a_la_publicada(self):
        self.subir_y_publicar(fecha_corte=D(2026, 11, 9))
        for f in (D(2026, 11, 9), D(2026, 10, 30)):
            res = self.subir(fecha_corte=f)
            self.assertTrue(res.bloqueada)
            self.assertIn('la carga publicada es del 09-11-2026', self.detalles(res, 'bloquea'))

    def test_borrador_obsoleto_no_se_publica(self):
        self.subir_y_publicar(fecha_corte=D(2026, 11, 9))
        a = self.subir(fecha_corte=D(2026, 11, 20)).carga
        b = self.subir(fecha_corte=D(2026, 11, 27)).carga
        servicios.publicar(b, self.novus)
        with self.assertRaises(servicios.ErrorCarga) as e:
            servicios.publicar(a, self.novus)
        self.assertIn('volver a subirlo', str(e.exception))

    def test_anular_vuelve_a_la_anterior_y_permite_subir_la_misma_fecha(self):
        primera = self.subir_y_publicar(fecha_corte=D(2026, 11, 9))
        segunda = self.subir_y_publicar(fecha_corte=D(2026, 11, 27))
        self.assertTrue(self.subir(fecha_corte=D(2026, 11, 27)).bloqueada)
        with self.assertRaises(servicios.ErrorCarga):
            servicios.anular(segunda, self.novus, '')
        servicios.anular(segunda, self.novus, 'venía con un error en GASTOS')
        primera.refresh_from_db()
        segunda.refresh_from_db()
        self.assertEqual(primera.estado, Carga.Estado.PUBLICADA)
        self.assertEqual(segunda.estado, Carga.Estado.ANULADA)
        self.assertFalse(self.subir(fecha_corte=D(2026, 11, 27)).bloqueada)

    def test_descartar_borrador(self):
        res = self.subir()
        servicios.descartar(res.carga, self.novus)
        self.assertFalse(Carga.objects.exists())


class CambiosDeGastosTest(Base):
    def setUp(self):
        self.subir_y_publicar(gastos=[gasto(i, 1000 * i) for i in range(1, 201)])

    def test_gasto_cambiado_es_aviso_y_queda_registrado(self):
        g = [gasto(i, 1000 * i) for i in range(1, 201)]
        g[0] = gasto(1, 999, periodo=D(2026, 9, 1))
        g.append(gasto(201, 5))
        res = self.subir(fecha_corte=D(2026, 11, 27), gastos=g)
        self.assertFalse(res.bloqueada, res.validaciones)
        self.assertIn('1 gastos cambiaron', self.detalles(res, 'aviso'))
        cambios = {c.campo: (c.antes, c.despues) for c in res.carga.cambios_gasto.filter(corr='1')}
        self.assertEqual(cambios['monto'], ('1000', '999'))
        self.assertEqual(cambios['periodo'], ('2026-10-01', '2026-09-01'))

    def test_muchos_cambios_bloquea(self):
        g = [gasto(i, 1000 * i + (1 if i <= 5 else 0)) for i in range(1, 201)]  # 5 de 200 = 2,5%
        res = self.subir(fecha_corte=D(2026, 11, 27), gastos=g)
        self.assertTrue(res.bloqueada)
        self.assertIn('Parece una base distinta', self.detalles(res, 'bloquea'))
        with override_settings(CARGA_UMBRAL_CAMBIOS_PCT=5):
            self.assertFalse(self.subir(fecha_corte=D(2026, 11, 27), gastos=g).bloqueada)

    def test_cambios_solo_de_cuenta_no_cuentan_para_el_umbral_y_quedan_pendientes(self):
        g = [gasto(i, 1000 * i, cc='M.02' if i <= 20 else 'M.01') for i in range(1, 201)]  # 20 de 200 = 10%, solo cuenta
        res = self.subir(fecha_corte=D(2026, 11, 27), gastos=g)
        self.assertFalse(res.bloqueada, res.validaciones)
        self.assertIn('20 gastos cambiaron solo de cuenta', self.detalles(res, 'aviso'))
        pendientes = res.carga.cambios_gasto.filter(pendiente_revision=True)
        self.assertEqual(pendientes.count(), 20)
        self.assertEqual(servicios.marcar_cambios_revisados(res.carga, self.novus, ['1', '2']), 2)
        self.assertEqual(pendientes.count(), 18)
        servicios.publicar(res.carga, self.novus)  # pendientes de revisión no impiden publicar

    def test_gasto_eliminado_requiere_confirmacion(self):
        g = [gasto(i, 1000 * i) for i in range(2, 201)]
        res = self.subir(fecha_corte=D(2026, 11, 27), gastos=g)
        self.assertFalse(res.bloqueada)
        carga = res.carga
        self.assertTrue(carga.pendiente_confirmar_eliminaciones)
        self.assertIn('faltan 1 gastos', self.detalles(res, 'confirmar'))
        with self.assertRaises(servicios.ErrorCarga):
            servicios.publicar(carga, self.novus)
        with self.assertRaises(servicios.ErrorCarga):
            servicios.confirmar_eliminaciones(carga, self.novus, ' ')
        servicios.confirmar_eliminaciones(carga, self.novus, 'factura mal ingresada')
        servicios.publicar(carga, self.novus)
        e = carga.eliminaciones_gasto.get()
        self.assertEqual((e.corr, e.contenido['monto'], e.motivo, e.confirmada_por), ('1', '1000', 'factura mal ingresada', self.novus))
        self.assertEqual(Gasto.objects.filter(carga=carga).count(), 199)

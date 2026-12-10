"""Tests con cargas reales (datos de clientes, fuera del repo). Se saltan si CARGAS_PRUEBA_DIR no está definida.

Estructura esperada de la carpeta:
    BEFCO/carga <código> <nombre> <fecha>.xlsx     cargas vigentes
    LN/carga <código> <nombre> <fecha>.xlsx
    anteriores/carga ...xlsx                       una carga anterior de alguna obra, para probar la comparación
(los archivos "carga inicial ..." se ignoran aquí: son del paso de proyecciones)

Las cargas con correlativos repetidos o vacíos deben quedar bloqueadas. Para probar el resto de la importación con ellas,
el test arma una copia temporal con esos correlativos renombrados ("4352" -> "4352-dup1") o completados ("sin-corr-1");
el archivo original no se toca.
"""
import collections
import glob
import os
import re
import tempfile
import unittest

import openpyxl
from django.conf import settings
from django.test import TestCase, tag

from acceso.models import Usuario
from obras.models import Empresa, Obra

from . import servicios
from .importador import a_texto, importar
from .models import MODELOS_DETALLE, Carga

DIR = settings.CARGAS_PRUEBA_DIR
NOMBRE = re.compile(r'carga (\S+) (.+) (\d{4}-\d{2}-\d{2})\.xlsx$')
SUMAS = {'gastos': 'monto', 'oc_lineas': 'monto_por_recibir', 'sc_lineas': 'saldo_pesos', 'inventario': 'stock_valorizado',
         'presupuesto': 'presupuesto'}


def cargas_de(sub):
    return sorted(f for f in glob.glob(os.path.join(DIR, sub, 'carga *.xlsx')) if not os.path.basename(f).startswith('carga inicial'))


def leer_excel(ruta):
    """{hoja: (encabezados, filas no vacías)}"""
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    out = {}
    for ws in wb.worksheets:
        it = ws.iter_rows(values_only=True)
        enc = next(it, None) or ()
        out[ws.title] = (list(enc), [r for r in it if any(v not in (None, '') for v in r)])
    wb.close()
    return out


def correlativos_con_problema(hojas):
    """Correlativos repetidos con líneas distintas, más '' si hay líneas sin correlativo."""
    enc, filas = hojas['gastos']
    i = enc.index('corr')
    otras = [j for j, c in enumerate(enc) if c not in ('corr', 'fila_ccg')]
    por = collections.defaultdict(set)
    for r in filas:
        por[a_texto(r[i])].add(tuple(r[j] for j in otras))
    return {c for c, v in por.items() if len(v) > 1 or c == ''}


def copia_corregida(ruta, problemas, carpeta):
    """Copia del archivo con los correlativos repetidos renombrados (segunda aparición en adelante) y los vacíos completados."""
    wb = openpyxl.load_workbook(ruta)
    ws = wb['gastos']
    col = [c.value for c in ws[1]].index('corr') + 1
    vistos = collections.Counter()
    for r in range(2, ws.max_row + 1):
        celda = ws.cell(r, col)
        c = a_texto(celda.value)
        if c == '' and '' in problemas and any(v not in (None, '') for v in next(ws.iter_rows(min_row=r, max_row=r, values_only=True))):
            vistos[''] += 1
            celda.value = f'sin-corr-{vistos[""]}'
        elif c and c in problemas:
            vistos[c] += 1
            if vistos[c] > 1:
                celda.value = f'{c}-dup{vistos[c] - 1}'
    salida = os.path.join(carpeta, os.path.basename(ruta))
    wb.save(salida)
    return salida


@tag('reales')  # lentos (leen los Excel reales): python manage.py test --exclude-tag=reales para omitirlos
@unittest.skipUnless(DIR and os.path.isdir(DIR), 'CARGAS_PRUEBA_DIR no definida: se omiten las pruebas con cargas reales')
class CargasRealesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.novus = Usuario.objects.create_user('novus@x.cl', nombre='N', apellido='F', es_novus=True)
        cls.empresas = {e: Empresa.objects.create(nombre=e, codigo=e) for e in ('BEFCO', 'LN')}

    def obra_para(self, empresa, ruta):
        codigo, nombre, _ = NOMBRE.search(os.path.basename(ruta)).groups()
        obra, _ = Obra.objects.get_or_create(empresa=self.empresas[empresa], codigo=codigo, defaults=dict(
            nombre=nombre, sistema_origen='iConstruye' if empresa == 'BEFCO' else 'SAP'))
        return obra

    def comprobar_igual_al_excel(self, carga, hojas, ruta):
        for modelo in MODELOS_DETALLE:
            n_excel = len(hojas.get(modelo.HOJA, ([], []))[1])
            self.assertEqual(modelo.objects.filter(carga=carga).count(), n_excel, f'{ruta}: filas de la hoja {modelo.HOJA}')
        for hoja, campo in SUMAS.items():
            enc, filas = hojas[hoja]
            if not filas:
                continue
            i = enc.index(campo)
            esperado = sum(r[i] or 0 for r in filas)
            modelo = next(m for m in MODELOS_DETALLE if m.HOJA == hoja)
            obtenido = sum(v or 0 for v in modelo.objects.filter(carga=carga).values_list(campo, flat=True))
            self.assertAlmostEqual(obtenido, esperado, delta=0.01, msg=f'{ruta}: suma de {hoja}.{campo}')

    def test_cargas_vigentes(self):
        archivos = [('BEFCO', f) for f in cargas_de('BEFCO')] + [('LN', f) for f in cargas_de('LN')]
        self.assertTrue(archivos, f'no hay cargas en {DIR}')
        with tempfile.TemporaryDirectory() as tmp:
            for empresa, ruta in archivos:
                with self.subTest(archivo=os.path.basename(ruta)):
                    obra = self.obra_para(empresa, ruta)
                    hojas = leer_excel(ruta)
                    problemas = correlativos_con_problema(hojas)
                    res = importar(ruta, obra, self.novus, os.path.basename(ruta))
                    if problemas:
                        self.assertTrue(res.bloqueada, f'{ruta}: tiene correlativos repetidos o vacíos y no se bloqueó')
                        textos = ' '.join(t for _, _, t in res.validaciones)
                        if problemas - {''}:
                            self.assertIn('correlativos repetidos con líneas distintas', textos)
                        if '' in problemas:
                            self.assertIn('sin correlativo', textos)
                        ruta = copia_corregida(ruta, problemas, tmp)
                        res = importar(ruta, obra, self.novus, os.path.basename(ruta))
                    self.assertFalse(res.bloqueada, f'{ruta}: {res.de_nivel("bloquea")}')
                    self.comprobar_igual_al_excel(res.carga, hojas, ruta)
                    servicios.publicar(res.carga, self.novus)
                    self.assertEqual(obra.cuentas.filter(activa=True).count(), len(hojas['cuentas'][1]))

    def test_carga_siguiente_de_la_misma_obra(self):
        """Una carga anterior publicada y después la vigente de la misma obra: los cambios reales entre cargas
        consecutivas no deben bloquear, y la anterior ya no se puede volver a subir."""
        pares = []
        for ant in cargas_de('anteriores'):
            cod = NOMBRE.search(os.path.basename(ant)).group(1)
            for empresa in ('BEFCO', 'LN'):
                pares += [(empresa, ant, f) for f in cargas_de(empresa) if NOMBRE.search(os.path.basename(f)).group(1) == cod]
        if not pares:
            self.skipTest('no hay cargas en "anteriores" con su carga vigente')
        with tempfile.TemporaryDirectory() as tmp:
            for empresa, ant, vig in pares:
                with self.subTest(obra=os.path.basename(vig)):
                    obra = self.obra_para(empresa, vig)
                    archivos = []
                    for i, ruta in enumerate((ant, vig)):
                        problemas = correlativos_con_problema(leer_excel(ruta))
                        if problemas:
                            carpeta = os.path.join(tmp, f'{obra.pk}-{i}')
                            os.makedirs(carpeta, exist_ok=True)
                            ruta = copia_corregida(ruta, problemas, carpeta)
                        archivos.append(ruta)
                    res = importar(archivos[0], obra, self.novus)
                    self.assertFalse(res.bloqueada, res.de_nivel('bloquea'))
                    servicios.publicar(res.carga, self.novus)
                    res = importar(archivos[1], obra, self.novus)
                    self.assertFalse(res.bloqueada, res.de_nivel('bloquea'))
                    self.assertFalse(res.carga.pendiente_confirmar_eliminaciones, res.de_nivel('confirmar'))
                    cambios = res.carga.cambios_gasto
                    solo_cuenta = cambios.filter(pendiente_revision=True).values('corr').distinct().count()
                    contenido = cambios.filter(pendiente_revision=False).values('corr').distinct().count()
                    print(f'\n  {os.path.basename(vig)} respecto de {os.path.basename(ant)}: {contenido} gastos con cambio de contenido, '
                          f'{solo_cuenta} solo de cuenta (pendientes de revisión)')
                    servicios.publicar(res.carga, self.novus)
                    self.assertTrue(importar(archivos[0], obra, self.novus).bloqueada)
                    self.assertEqual(Carga.objects.filter(obra=obra, estado='publicada').count(), 1)

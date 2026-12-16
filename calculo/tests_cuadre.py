"""Test de cuadre: la web debe calcular exactamente lo mismo que el CCG (CLAUDE.md, principio central).

Para cada carga real de CARGAS_PRUEBA_DIR que tenga su "carga inicial" y su "referencia" (valores de la hoja CCG por
cuenta, generados por validar_carga.py en la carpeta referencias/), importa la carga, calcula con la proyección vigente
y compara cuenta por cuenta los 13 indicadores (tolerancia $1) y la UF ponderada. Si la referencia tiene la hoja
"mensual", compara también el ganado y el gastado de cada mes (filas "ganado" y "gastos" de la hoja CCG).

Única diferencia admitida, y explicada: gastos con período anterior al primer mes del CCG. El CCG no los suma porque no
tienen columna de mes; la web sí (la carga los informa con un aviso).
"""
import collections
import os
import tempfile
import unittest

import openpyxl
from django.conf import settings
from django.test import TestCase, tag

from acceso.models import Usuario
from cargas import tests_reales as tr
from cargas.importador import importar
from obras.models import Empresa, Obra

from .motor import CAMPOS, calcular, mensual, mes

DIR = settings.CARGAS_PRUEBA_DIR
TOL = 1.0
# indicador -> signo con que le afecta un gasto que el CCG no suma
AFECTA_FUERA = {'ejecutado': 1, 'comprometido': 1, 'gastado': 1, 'dinero_para_comprar': -1}


def leer_filas(ruta, hoja):
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    if hoja not in wb.sheetnames:
        wb.close()
        return []
    it = wb[hoja].iter_rows(values_only=True)
    enc = next(it, None)
    filas = [dict(zip(enc, r)) for r in it if r and r[0] is not None] if enc else []
    wb.close()
    return filas


def casos():
    """[(empresa, carga, carga inicial, referencia)] para las cargas que tienen los tres archivos."""
    out = []
    for empresa, sub in (('BEFCO', 'BEFCO'), ('LN', 'LN'), (None, 'anteriores')):
        for ruta in tr.cargas_de(sub):
            nombre = os.path.basename(ruta)
            inicial = os.path.join(os.path.dirname(ruta), nombre.replace('carga ', 'carga inicial ', 1))
            ref = os.path.join(DIR, 'referencias', nombre.replace('carga ', 'referencia ', 1))
            if os.path.exists(inicial) and os.path.exists(ref):
                out.append((empresa or ('LN' if tr.NOMBRE.search(nombre).group(1).startswith('B') else 'BEFCO'), ruta, inicial, ref))
    return out


@tag('reales')  # lentos (leen los Excel reales): python manage.py test --exclude-tag=reales para omitirlos
@unittest.skipUnless(DIR and os.path.isdir(DIR), 'CARGAS_PRUEBA_DIR no definida: se omite el cuadre contra CCG reales')
class CuadreContraCCGTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.novus = Usuario.objects.create_user('novus@x.cl', nombre='N', apellido='F', es_novus=True)

    def test_cuadre(self):
        lista = casos()
        if not lista:
            self.skipTest(f'no hay cargas con carga inicial y referencia en {DIR}')
        with tempfile.TemporaryDirectory() as tmp:
            for i, (empresa, ruta, inicial, ref) in enumerate(lista):
                nombre = os.path.basename(ruta)
                with self.subTest(carga=nombre):
                    codigo, nom, _ = tr.NOMBRE.search(nombre).groups()
                    # cada carga en su propia empresa y obra: así se cuadran dos fechas de la misma obra sin compararlas
                    emp = Empresa.objects.create(nombre=f'{empresa} {i}', codigo=f'{empresa}-{i}')
                    obra = Obra.objects.create(empresa=emp, codigo=codigo, nombre=nom,
                                               sistema_origen='iConstruye' if empresa == 'BEFCO' else 'SAP')
                    problemas = tr.correlativos_con_problema(tr.leer_excel(ruta))
                    if problemas:
                        carpeta = os.path.join(tmp, str(i))
                        os.makedirs(carpeta)
                        ruta = tr.copia_corregida(ruta, problemas, carpeta)
                    res = importar(ruta, obra, self.novus, nombre)
                    self.assertFalse(res.bloqueada, res.de_nivel('bloquea'))
                    carga = res.carga

                    vigentes = collections.defaultdict(float)
                    for d in leer_filas(inicial, 'proyecciones_historicas'):
                        if d.get('vigente') == 'sí':
                            vigentes[d['cc']] += d.get('proyeccion') or 0
                    web = calcular(carga, vigentes)

                    fuera = collections.defaultdict(float)  # gastos que el CCG no suma (período antes del primer mes)
                    pm = mes(carga.primer_mes)
                    for cc, monto, periodo in carga.gasto_set.values_list('cc', 'monto', 'periodo'):
                        if pm and periodo and mes(periodo) < pm and monto:
                            fuera[cc] += monto

                    diferencias = []
                    for fila in leer_filas(ref, 'ccg'):
                        cc = str(fila['cc'])
                        for campo in CAMPOS:
                            if campo not in fila:
                                continue
                            esperado = (fila[campo] or 0) + AFECTA_FUERA.get(campo, 0) * fuera.get(cc, 0)
                            obtenido = web.valor(cc, campo)
                            if abs(obtenido - esperado) > TOL:
                                diferencias.append(f'{cc} {campo}: CCG {esperado:,.0f} / web {obtenido:,.0f}')
                    # ganado y gastado de cada mes (filas "ganado" y "gastos" de la hoja CCG; GAN-GAS acumulado)
                    web_mes = {m: (g, s) for m, g, s in mensual(carga, web)}
                    for fila in leer_filas(ref, 'mensual'):
                        m = mes(fila['periodo'])
                        g, s = web_mes.pop(m, (0.0, 0.0))
                        if abs(g - (fila['ganado'] or 0)) > TOL or abs(s - (fila['gastado'] or 0)) > TOL:
                            diferencias.append(f'{m:%Y-%m} ganado CCG {fila["ganado"] or 0:,.0f} / web {g:,.0f}; '
                                               f'gastado CCG {fila["gastado"] or 0:,.0f} / web {s:,.0f}')
                    self.assertEqual(diferencias, [], f'{nombre}: {len(diferencias)} diferencias')
                    if carga.uf_ponderada_ccg:
                        self.assertAlmostEqual(web.uf_ponderada, carga.uf_ponderada_ccg, places=2)
                    if fuera:
                        print(f'\n  {nombre}: diferencia explicada por gastos antes del primer mes: '
                              + ', '.join(f'{cc} ${m:,.0f}' for cc, m in fuera.items()))

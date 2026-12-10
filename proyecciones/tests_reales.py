"""Carga inicial con archivos reales (se salta sin CARGAS_PRUEBA_DIR): después de publicar la carga y subir la carga
inicial, la proyección vigente de la web debe ser la del CCG en cada cuenta, y el cálculo con esas proyecciones debe
cuadrar con el CCG (resultado)."""
import os
import tempfile
import unittest

from django.conf import settings
from django.test import TestCase, tag

from acceso.models import Usuario
from calculo import calcular
from calculo import tests_cuadre as tc
from cargas import servicios as servicios_carga
from cargas import tests_reales as tr
from cargas.importador import importar
from obras.models import Empresa, Obra

from .carga_inicial import importar_carga_inicial
from .servicios import resultado_final, vigentes

DIR = settings.CARGAS_PRUEBA_DIR


@tag('reales')  # lentos (leen los Excel reales): python manage.py test --exclude-tag=reales para omitirlos
@unittest.skipUnless(DIR and os.path.isdir(DIR), 'CARGAS_PRUEBA_DIR no definida: se omite la carga inicial con archivos reales')
class CargaInicialRealTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.novus = Usuario.objects.create_user('novus@x.cl', nombre='N', apellido='F', es_novus=True)

    def test_carga_inicial_reales(self):
        lista = [c for c in tc.casos() if os.path.dirname(c[1]) != os.path.join(DIR, 'anteriores')]
        if not lista:
            self.skipTest('no hay cargas vigentes con carga inicial y referencia')
        with tempfile.TemporaryDirectory() as tmp:
            for i, (empresa, ruta, inicial, ref) in enumerate(lista):
                nombre = os.path.basename(ruta)
                with self.subTest(carga=nombre):
                    codigo, nom, _ = tr.NOMBRE.search(nombre).groups()
                    emp = Empresa.objects.create(nombre=f'{empresa} {i}', codigo=f'{empresa}-{i}')
                    obra = Obra.objects.create(empresa=emp, codigo=codigo, nombre=nom,
                                               sistema_origen='iConstruye' if empresa == 'BEFCO' else 'SAP')
                    problemas = tr.correlativos_con_problema(tr.leer_excel(ruta))
                    if problemas:
                        carpeta = os.path.join(tmp, str(i))
                        os.makedirs(carpeta)
                        ruta = tr.copia_corregida(ruta, problemas, carpeta)
                    res = importar(ruta, obra, self.novus)
                    self.assertFalse(res.bloqueada, res.de_nivel('bloquea'))
                    carga = servicios_carga.publicar(res.carga, self.novus)

                    ini = importar_carga_inicial(inicial, obra, self.novus)
                    self.assertFalse(ini.bloqueada, ini.validaciones)
                    proy = vigentes(obra)
                    web = calcular(carga, proy)
                    diferencias = []
                    for fila in tc.leer_filas(ref, 'ccg'):
                        cc = str(fila['cc'])
                        for campo in ('proyeccion', 'resultado'):  # los que dependen de la proyección
                            if campo not in fila:
                                continue
                            esperado = fila[campo] or 0
                            if abs(web.valor(cc, campo) - esperado) > tc.TOL:
                                diferencias.append(f'{cc} {campo}: CCG {esperado:,.0f} / web {web.valor(cc, campo):,.0f}')
                    self.assertEqual(diferencias, [], f'{nombre}: {len(diferencias)} diferencias')
                    print(f'\n  {nombre}: {ini.validaciones[-1][2]}')
                    resumen = tc.leer_filas(inicial, 'resumen_mensual') if 'resumen_mensual' in tr.leer_excel(inicial) else []
                    if resumen:  # obras con hoja RESUMEN: el resultado final de la web es el del Excel
                        ultimo = max(d['periodo'] for d in resumen)
                        excel = sum(d['monto'] for d in resumen if d['periodo'] == ultimo and d['tipo'] == 'resultado_final')
                        self.assertAlmostEqual(resultado_final(obra, web), excel, delta=1000, msg=f'{nombre}: resultado final')
                        print(f'  resultado final: web {resultado_final(obra, web):,.0f} / RESUMEN {excel:,.0f}')
                    if empresa == 'LN':  # en LN no hay hojitas en el Excel: todo entra como monto directo
                        self.assertFalse(obra.cuentas.filter(proyeccion__lineas__isnull=False).exists())

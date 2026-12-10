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


class ComentarioTest(Base):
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


def archivo_inicial(historicas, lineas):
    return ct.archivo({
        'proyecciones_historicas': (['cc', 'periodo', 'proyeccion', 'vigente'], historicas),
        'proyeccion_lineas': (['cc', 'origen', 'seccion', 'descripcion', 'unidad', 'cantidad', 'precio_unitario', 'total', 'formula_excel'],
                              lineas),
    })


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
        su = Usuario.objects.create_superuser('su@x.cl', nombre='S', apellido='U')
        self.client.force_login(su)
        from cargas.models import Carga
        for url in (f'/admin/proyecciones/proyeccion/{self.m01.proyeccion.pk}/change/', f'/admin/proyecciones/cierre/{cierre.pk}/change/',
                    f'/admin/proyecciones/comentario/{c.pk}/change/', f'/admin/cargas/carga/{Carga.objects.first().pk}/change/',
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

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase

from obras.models import Empresa, Obra

from .models import MembresiaObra, Rol, Usuario
from .permisos import obras_visibles, tiene_permiso


class PermisosTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('crear_roles', verbosity=0)
        cls.befco = Empresa.objects.create(nombre='BEFCO', codigo='BEFCO')
        cls.ln = Empresa.objects.create(nombre='LN', codigo='LN')
        cls.sf = Obra.objects.create(empresa=cls.befco, codigo='371', nombre='San Francisco', sistema_origen='iConstruye')
        cls.lira = Obra.objects.create(empresa=cls.befco, codigo='374', nombre='Lira', sistema_origen='iConstruye')
        cls.o209 = Obra.objects.create(empresa=cls.ln, codigo='209', nombre='Obra 209', sistema_origen='SAP')
        cls.r_admin = Rol.objects.get(codigo='administrador_obra')
        cls.r_ger = Rol.objects.get(codigo='gerencia')
        cls.novus = Usuario.objects.create_user('novus@x.cl', nombre='N', apellido='F', es_novus=True)
        cls.admin = Usuario.objects.create_user('admin@x.cl', nombre='A', apellido='O', rol=cls.r_admin)
        cls.gerente = Usuario.objects.create_user('gerente@x.cl', nombre='G', apellido='P', rol=cls.r_ger,
                                                  cargo='Gerente de proyectos')
        MembresiaObra.objects.create(usuario=cls.admin, obra=cls.sf)
        MembresiaObra.objects.create(usuario=cls.gerente, obra=cls.sf)
        MembresiaObra.objects.create(usuario=cls.gerente, obra=cls.lira)

    def test_novus_puede_todo(self):
        for obra in (self.sf, self.lira, self.o209):
            self.assertTrue(tiene_permiso(self.novus, 'proyeccion.editar', obra))
        self.assertEqual(obras_visibles(self.novus).count(), 3)

    def test_admin_de_obra_edita_solo_su_obra(self):
        self.assertTrue(tiene_permiso(self.admin, 'proyeccion.editar', self.sf))
        self.assertFalse(tiene_permiso(self.admin, 'obra.ver', self.lira))
        self.assertEqual(list(obras_visibles(self.admin)), [self.sf])

    def test_gerencia_solo_lectura_en_varias_obras(self):
        self.assertTrue(tiene_permiso(self.gerente, 'obra.ver', self.lira))
        self.assertTrue(tiene_permiso(self.gerente, 'detalle.ver', self.sf))
        self.assertFalse(tiene_permiso(self.gerente, 'proyeccion.editar', self.sf))
        self.assertEqual(obras_visibles(self.gerente).count(), 2)

    def test_cargo_se_muestra_en_lugar_del_rol(self):
        self.assertEqual(self.gerente.rol_visible, 'Gerente de proyectos')
        self.assertEqual(self.admin.rol_visible, 'Administrador de obra')
        self.assertEqual(self.novus.rol_visible, 'Novus')

    def test_cargo_solo_en_roles_que_lo_permiten(self):
        self.admin.cargo = 'Jefe de oficina técnica'
        with self.assertRaises(ValidationError):
            self.admin.full_clean()

    def test_novus_no_lleva_rol(self):
        self.novus.rol = self.r_admin
        with self.assertRaises(ValidationError):
            self.novus.full_clean()

    def test_membresia_inactiva_no_da_acceso(self):
        MembresiaObra.objects.filter(usuario=self.admin).update(activa=False)
        self.assertFalse(tiene_permiso(self.admin, 'obra.ver', self.sf))

    def test_sin_rol_no_ve_nada(self):
        u = Usuario.objects.create_user('sinrol@x.cl', nombre='S', apellido='R')
        MembresiaObra.objects.create(usuario=u, obra=self.sf)
        self.assertFalse(tiene_permiso(u, 'obra.ver', self.sf))
        self.assertEqual(obras_visibles(u).count(), 0)

    def test_rol_de_obra_permite_una_sola_obra_activa(self):
        with self.assertRaises(ValidationError):
            MembresiaObra(usuario=self.admin, obra=self.lira).clean()

    def test_varias_obras_solo_en_una_empresa(self):
        with self.assertRaises(ValidationError):
            MembresiaObra(usuario=self.gerente, obra=self.o209).clean()

    def test_cambiar_rol_valida_obras_que_ya_tiene(self):
        # gerente con dos obras no puede pasar a un rol de una sola obra
        self.gerente.rol = self.r_admin
        self.gerente.cargo = ''
        with self.assertRaises(ValidationError):
            self.gerente.full_clean()

    def test_permiso_desconocido_falla(self):
        with self.assertRaises(ValueError):
            tiene_permiso(self.admin, 'no.existe', self.sf)


class SinAvisosDeLoginTest(TestCase):
    """Al iniciar sesión no aparece ningún aviso ("Iniciaste sesión correctamente…"): ocupaba espacio en la ficha."""
    def test_allauth_no_deja_mensajes(self):
        from django.contrib.messages import get_messages
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.backends.db import SessionStore
        from django.test import RequestFactory

        from .adapters import CuentaAdapter
        request = RequestFactory().get('/')
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        CuentaAdapter(request).add_message(request, 20, 'account/messages/logged_in.txt', {'user': None})
        CuentaAdapter(request).add_message(request, 20, message='Cuenta conectada')
        self.assertEqual(list(get_messages(request)), [])
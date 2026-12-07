from types import SimpleNamespace

from allauth.core.exceptions import ImmediateHttpResponse
from django.test import RequestFactory, TestCase, override_settings

from .adapters import GoogleAdapter
from .models import RegistroIngreso, Usuario


class LoginContrasenaTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.u = Usuario.objects.create_user('ao@x.cl', password='clave-123', nombre='A', apellido='O')

    @override_settings(LOGIN_CON_CONTRASENA=True)
    def test_con_contrasena_habilitada_entra_y_registra(self):
        r = self.client.post('/cuentas/login/', {'login': 'ao@x.cl', 'password': 'clave-123'})
        self.assertEqual(r.status_code, 302)
        reg = RegistroIngreso.objects.get()
        self.assertTrue(reg.exitoso)
        self.assertEqual(reg.usuario, self.u)

    @override_settings(LOGIN_CON_CONTRASENA=True)
    def test_contrasena_incorrecta_registra_fallido(self):
        self.client.post('/cuentas/login/', {'login': 'ao@x.cl', 'password': 'mala'})
        reg = RegistroIngreso.objects.get()
        self.assertFalse(reg.exitoso)
        self.assertEqual(reg.email, 'ao@x.cl')

    @override_settings(LOGIN_CON_CONTRASENA=False)
    def test_sin_contrasena_habilitada_no_entra(self):
        r = self.client.post('/cuentas/login/', {'login': 'ao@x.cl', 'password': 'clave-123'})
        self.assertEqual(r.status_code, 200)  # vuelve al formulario
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_inicio_exige_login(self):
        r = self.client.get('/')
        self.assertEqual(r.status_code, 302)
        self.assertIn('/cuentas/login/', r['Location'])

    def test_sesion_de_12_horas(self):
        from django.conf import settings
        self.assertEqual(settings.SESSION_COOKIE_AGE, 12 * 3600)
        self.assertFalse(settings.SESSION_SAVE_EVERY_REQUEST)


class GoogleAdapterTest(TestCase):
    def setUp(self):
        self.req = RequestFactory().get('/cuentas/google/login/callback/', REMOTE_ADDR='10.0.0.1',
                                        HTTP_USER_AGENT='Prueba')
        self.conectados = []

    def social(self, email, existente=False, usuario=None):
        return SimpleNamespace(
            is_existing=existente, user=usuario or SimpleNamespace(email=email),
            account=SimpleNamespace(extra_data={'email': email}),
            connect=lambda request, u: self.conectados.append(u))

    def test_correo_no_registrado_se_rechaza_y_queda_registrado(self):
        with self.assertRaises(ImmediateHttpResponse) as e:
            GoogleAdapter().pre_social_login(self.req, self.social('desconocido@gmail.com'))
        self.assertIn('error=sin_cuenta', e.exception.response['Location'])
        reg = RegistroIngreso.objects.get()
        self.assertFalse(reg.exitoso)
        self.assertEqual((reg.email, reg.ip, reg.navegador), ('desconocido@gmail.com', '10.0.0.1', 'Prueba'))

    def test_correo_registrado_se_conecta(self):
        u = Usuario.objects.create_user('Nico@Gmail.com', nombre='N', apellido='F')
        GoogleAdapter().pre_social_login(self.req, self.social('nico@gmail.com'))
        self.assertEqual(self.conectados, [u])

    def test_usuario_desactivado_se_rechaza(self):
        Usuario.objects.create_user('baja@gmail.com', nombre='B', apellido='J', is_active=False)
        with self.assertRaises(ImmediateHttpResponse) as e:
            GoogleAdapter().pre_social_login(self.req, self.social('baja@gmail.com'))
        self.assertIn('error=inactivo', e.exception.response['Location'])
        self.assertEqual(RegistroIngreso.objects.get().motivo, 'Usuario desactivado')

    def test_ip_real_detras_del_proxy(self):
        req = RequestFactory().get('/', HTTP_X_FORWARDED_FOR='200.1.2.3, 10.0.0.9', REMOTE_ADDR='10.0.0.9')
        from .utils import ip_de
        self.assertEqual(ip_de(req), '200.1.2.3')

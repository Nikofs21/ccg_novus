"""Login: solo usuarios creados por Novus, con Google. Basado en los adaptadores de Hugin.

- Nadie se registra solo (sin registro público).
- Una cuenta de Google entra solo si su correo ya existe como usuario; la primera vez se conecta sola.
- El login con email y contraseña solo existe si LOGIN_CON_CONTRASENA=True (desarrollo local).
- Los intentos rechazados quedan en RegistroIngreso.
"""
from allauth.account.adapter import DefaultAccountAdapter
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.conf import settings
from django.contrib.auth import get_user_model
from django.shortcuts import redirect
from django.urls import reverse

from .utils import registrar_ingreso


def _rechazar(request, email, motivo, codigo):
    registrar_ingreso(request, email=email, exitoso=False, motivo=motivo)
    raise ImmediateHttpResponse(redirect(f'{reverse("account_login")}?error={codigo}'))


class CuentaAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        return False

    def authenticate(self, request, **credentials):
        # Sin LOGIN_CON_CONTRASENA no hay login con contraseña: solo Google
        if not settings.LOGIN_CON_CONTRASENA:
            return None
        return super().authenticate(request, **credentials)

    def add_message(self, *args, **kwargs):
        # Sin avisos de allauth ("Iniciaste sesión…", "Cuenta conectada…", "Cerraste sesión"): se acumulaban hasta la
        # primera pantalla que muestra mensajes (la ficha) y ocupaban espacio. Los rechazos de login van por ?error=.
        return None


class GoogleAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request, sociallogin):
        return False

    def pre_social_login(self, request, sociallogin):
        email = (getattr(sociallogin.user, 'email', '') or sociallogin.account.extra_data.get('email', '')).lower()
        if sociallogin.is_existing:
            usuario = sociallogin.user
        else:
            usuario = get_user_model().objects.filter(email__iexact=email).first() if email else None
            if usuario is None:
                _rechazar(request, email, 'Correo no registrado en la plataforma', 'sin_cuenta')
        if not usuario.is_active:
            _rechazar(request, email, 'Usuario desactivado', 'inactivo')
        if not sociallogin.is_existing:
            sociallogin.connect(request, usuario)

from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver

from .utils import registrar_ingreso


@receiver(user_logged_in)
def ingreso_exitoso(sender, request, user, **kwargs):
    registrar_ingreso(request, usuario=user)


@receiver(user_login_failed)
def ingreso_fallido(sender, credentials, request=None, **kwargs):
    email = credentials.get('email') or credentials.get('username') or ''
    registrar_ingreso(request, email=str(email), exitoso=False, motivo='Email o contraseña incorrectos')

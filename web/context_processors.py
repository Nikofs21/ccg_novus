from django.conf import settings


def login(request):
    return {
        'login_con_contrasena': settings.LOGIN_CON_CONTRASENA,
        'google_configurado': bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET),
    }

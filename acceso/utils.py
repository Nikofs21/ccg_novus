def ip_de(request):
    """IP del cliente. En Railway la app está detrás de un proxy: la IP real viene primero en X-Forwarded-For."""
    if request is None:
        return None
    xff = request.META.get('HTTP_X_FORWARDED_FOR', '')
    ip = xff.split(',')[0].strip() if xff else request.META.get('REMOTE_ADDR')
    return ip or None


def navegador_de(request):
    return (request.META.get('HTTP_USER_AGENT', '') if request is not None else '')[:300]


def registrar_ingreso(request, usuario=None, email='', exitoso=True, motivo=''):
    from .models import RegistroIngreso
    RegistroIngreso.objects.create(
        usuario=usuario, email=(email or (usuario.email if usuario else ''))[:254], exitoso=exitoso,
        motivo=motivo[:180], ip=ip_de(request), navegador=navegador_de(request))

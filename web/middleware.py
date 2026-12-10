"""Registro de uso diario (respaldo ante reclamos por uso de la plataforma): una fila por usuario, obra y día con la
primera y última visita y las páginas vistas. No se guarda cada clic."""
from django.db.models import F
from django.utils import timezone

from acceso.models import UsoDiario

VISTAS_REGISTRADAS = {'inicio', 'resumen', 'cuentas'}


class UsoDiarioMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            self.registrar(request, response)
        except Exception:  # el registro nunca debe romper la página
            pass
        return response

    def registrar(self, request, response):
        rm = getattr(request, 'resolver_match', None)
        if (request.method != 'GET' or response.status_code != 200 or not rm or rm.url_name not in VISTAS_REGISTRADAS
                or not request.user.is_authenticated):
            return
        ahora = timezone.now()
        obra_id = rm.kwargs.get('obra_id')
        uso, creado = UsoDiario.objects.get_or_create(
            usuario=request.user, obra_id=obra_id, fecha=timezone.localdate(),
            defaults=dict(primera_visita=ahora, ultima_visita=ahora, paginas=1))
        if not creado:
            UsoDiario.objects.filter(pk=uso.pk).update(ultima_visita=ahora, paginas=F('paginas') + 1)

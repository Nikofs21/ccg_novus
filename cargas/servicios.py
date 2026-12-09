"""Acciones sobre una carga ya importada. Todas son solo de Novus."""
from django.db import transaction
from django.utils import timezone

from obras.models import Cuenta

from .models import Carga, Validacion


class ErrorCarga(Exception):
    pass


def _exigir_novus(usuario, accion):
    if not (usuario and usuario.is_authenticated and usuario.es_novus):
        raise ErrorCarga(f'Solo Novus puede {accion}.')


def _bloquear(carga):
    return Carga.objects.select_for_update().get(pk=carga.pk)


def publicada_de(obra):
    return obra.cargas.filter(estado=Carga.Estado.PUBLICADA).first()


@transaction.atomic
def publicar(carga, usuario):
    """El borrador pasa a publicada; la publicada anterior queda reemplazada. Actualiza el catálogo de cuentas."""
    _exigir_novus(usuario, 'publicar cargas')
    carga = _bloquear(carga)
    if carga.estado != Carga.Estado.BORRADOR:
        raise ErrorCarga(f'Solo se publica un borrador; esta carga está {carga.get_estado_display().lower()}.')
    if carga.pendiente_confirmar_eliminaciones:
        raise ErrorCarga('Faltan gastos que estaban publicados: primero hay que confirmar que se eliminaron a propósito.')
    actual = carga.obra.cargas.select_for_update().filter(estado=Carga.Estado.PUBLICADA).first()
    if (actual.pk if actual else None) != carga.comparada_con_id:
        raise ErrorCarga('La carga publicada cambió desde que se subió este archivo (los gastos se compararon contra otra). '
                         'Hay que volver a subirlo.')
    if actual:
        actual.estado = Carga.Estado.REEMPLAZADA
        actual.save(update_fields=['estado'])
    carga.estado = Carga.Estado.PUBLICADA
    carga.publicada_por, carga.publicada_en = usuario, timezone.now()
    carga.save(update_fields=['estado', 'publicada_por', 'publicada_en'])
    actualizar_catalogo(carga)
    return carga


@transaction.atomic
def anular(carga, usuario, motivo):
    """Anula la carga publicada: deja de verse y la anterior vuelve a quedar publicada. Es la única forma de volver a
    subir una carga con la misma fecha de corte (para corregirla)."""
    _exigir_novus(usuario, 'anular cargas')
    if not (motivo or '').strip():
        raise ErrorCarga('Hay que indicar el motivo de la anulación.')
    carga = _bloquear(carga)
    if carga.estado != Carga.Estado.PUBLICADA:
        raise ErrorCarga('Solo se anula la carga publicada.')
    carga.estado = Carga.Estado.ANULADA
    carga.anulada_por, carga.anulada_en, carga.motivo_anulacion = usuario, timezone.now(), motivo.strip()
    carga.save(update_fields=['estado', 'anulada_por', 'anulada_en', 'motivo_anulacion'])
    anterior = (carga.obra.cargas.select_for_update().filter(estado=Carga.Estado.REEMPLAZADA)
                .order_by('-publicada_en').first())
    if anterior:
        anterior.estado = Carga.Estado.PUBLICADA
        anterior.save(update_fields=['estado'])
        actualizar_catalogo(anterior)
    return anterior


@transaction.atomic
def confirmar_eliminaciones(carga, usuario, motivo):
    """Novus confirma que los gastos que faltan respecto de la publicada se eliminaron a propósito."""
    _exigir_novus(usuario, 'confirmar eliminaciones')
    if not (motivo or '').strip():
        raise ErrorCarga('Hay que indicar el motivo.')
    carga = _bloquear(carga)
    if carga.estado != Carga.Estado.BORRADOR or not carga.pendiente_confirmar_eliminaciones:
        raise ErrorCarga('Esta carga no tiene eliminaciones pendientes de confirmar.')
    ahora = timezone.now()
    n = carga.eliminaciones_gasto.filter(confirmada_en__isnull=True).update(
        motivo=motivo.strip(), confirmada_por=usuario, confirmada_en=ahora)
    carga.pendiente_confirmar_eliminaciones = False
    carga.save(update_fields=['pendiente_confirmar_eliminaciones'])
    Validacion.objects.create(carga=carga, nivel='info', hoja='gastos',
                              detalle=f'{usuario} confirmó la eliminación de {n} gastos: {motivo.strip()}')
    return carga


def marcar_cambios_revisados(carga, usuario, corrs=None):
    """Marca como revisados los cambios de cuenta pendientes de una carga (todos, o solo los correlativos indicados).
    No bloquea nada: es el control de Novus de que las reclasificaciones son correctas."""
    _exigir_novus(usuario, 'revisar cambios de gastos')
    qs = carga.cambios_gasto.filter(pendiente_revision=True)
    if corrs is not None:
        qs = qs.filter(corr__in=corrs)
    return qs.update(pendiente_revision=False, revisado_por=usuario, revisado_en=timezone.now())


@transaction.atomic
def descartar(carga, usuario):
    """Borra un borrador (no deja rastro en el catálogo de cuentas, que solo se toca al publicar)."""
    _exigir_novus(usuario, 'descartar cargas')
    carga = _bloquear(carga)
    if carga.estado != Carga.Estado.BORRADOR:
        raise ErrorCarga('Solo se descarta un borrador.')
    carga.delete()


def actualizar_catalogo(carga):
    """Deja el catálogo de cuentas de la obra igual a la hoja "cuentas" de la carga: agrega las nuevas, actualiza
    nombre, familia y orden, y desactiva las que no vienen (se reactivan si vuelven)."""
    existentes = {c.cc: c for c in Cuenta.objects.filter(obra=carga.obra)}
    nuevas, cambiadas, vistas = [], [], set()
    for cc in carga.cuentacarga_set.order_by('orden'):
        vistas.add(cc.cc)
        c = existentes.get(cc.cc)
        if c is None:
            nuevas.append(Cuenta(obra=carga.obra, cc=cc.cc, nombre=cc.nombre, familia=cc.familia, orden=cc.orden))
        elif (c.nombre, c.familia, c.orden, c.activa) != (cc.nombre, cc.familia, cc.orden, True):
            c.nombre, c.familia, c.orden, c.activa = cc.nombre, cc.familia, cc.orden, True
            cambiadas.append(c)
    for cc, c in existentes.items():
        if cc not in vistas and c.activa:
            c.activa = False
            cambiadas.append(c)
    Cuenta.objects.bulk_create(nuevas)
    Cuenta.objects.bulk_update(cambiadas, ['nombre', 'familia', 'orden', 'activa'])

"""Acciones sobre proyecciones, cierres y comentarios."""
import datetime as dt

from django.db import transaction
from django.utils import timezone

from acceso.permisos import tiene_permiso
from calculo import CAMPOS, calcular
from cargas.models import Carga

from .models import CambioProyeccion, Cierre, CierreCuenta, Comentario, LineaProyeccion, Proyeccion, VersionComentario

CAMPOS_LINEA = ('seccion', 'descripcion', 'unidad', 'cantidad', 'precio_unitario', 'origen')
TOL = 0.5
DESCRIPCION_AJUSTE = 'Ajuste para dejar dinero para comprar en 0'


class ErrorProyeccion(Exception):
    pass


def _exigir_novus(usuario, accion):
    if not (usuario and usuario.is_authenticated and usuario.es_novus):
        raise ErrorProyeccion(f'Solo Novus puede {accion}.')


def _mes(d):
    return dt.date(d.year, d.month, 1)


def _foto_lineas(proyeccion):
    return [{c: getattr(li, c) for c in CAMPOS_LINEA} for li in proyeccion.lineas.all()]


def _limpiar_lineas(lineas):
    out = []
    for li in lineas or []:
        d = {c: li.get(c) for c in CAMPOS_LINEA}
        for c in ('seccion', 'descripcion', 'unidad', 'origen'):
            d[c] = str(d[c] or '').strip()
        try:
            d['cantidad'] = float(d['cantidad'] or 0)
            d['precio_unitario'] = float(d['precio_unitario'] or 0)
        except (TypeError, ValueError):
            raise ErrorProyeccion('Cantidad y precio unitario deben ser números.')
        out.append(d)
    return out


def total_de(monto_directo, lineas):
    """Con líneas, la suma de las líneas; sin líneas, el monto directo."""
    return sum(li['cantidad'] * li['precio_unitario'] for li in lineas) if lineas else (monto_directo or 0)


def proyeccion_de(cuenta):
    p, _ = Proyeccion.objects.get_or_create(cuenta=cuenta)
    return p


def vigentes(obra):
    """{cc: proyección vigente} de la obra, para el cálculo."""
    return dict(Proyeccion.objects.filter(cuenta__obra=obra).values_list('cuenta__cc', 'total'))


@transaction.atomic
def guardar_proyeccion(cuenta, usuario, monto_directo, lineas, version, motivo='', origen=None):
    """Guarda la proyección de una cuenta (monto directo y líneas de la hojita) y deja el cambio en el historial.
    version: la que tenía la proyección cuando el usuario empezó a editar; si otro guardó entremedio, no se pisa."""
    if origen != CambioProyeccion.Origen.CARGA_INICIAL and not tiene_permiso(usuario, 'proyeccion.editar', cuenta.obra):
        raise ErrorProyeccion('No tienes permiso para editar proyecciones en esta obra.')
    p = proyeccion_de(cuenta)
    p = Proyeccion.objects.select_for_update().get(pk=p.pk)
    if version is not None and p.version != version:
        quien = p.actualizada_por.get_full_name() if p.actualizada_por else 'otro usuario'
        raise ErrorProyeccion(f'{quien} guardó esta proyección mientras la editabas. Recarga para ver su versión antes de guardar.')
    lineas = _limpiar_lineas(lineas)
    monto_directo = float(monto_directo or 0)
    antes = _foto_lineas(p)
    if antes == lineas and abs(p.monto_directo - monto_directo) <= TOL and origen != CambioProyeccion.Origen.CARGA_INICIAL:
        return p  # nada cambió
    nuevo_total = total_de(monto_directo, lineas)
    if origen is None:
        origen = CambioProyeccion.Origen.EN_REUNION if usuario.es_novus else CambioProyeccion.Origen.ENTRE_REUNIONES
    CambioProyeccion.objects.create(
        proyeccion=p, usuario=usuario, rol=usuario.rol_visible if usuario else '', origen=origen,
        total_anterior=p.total, total_nuevo=nuevo_total, monto_directo_anterior=p.monto_directo, monto_directo_nuevo=monto_directo,
        lineas_antes=antes, lineas_despues=lineas, motivo=(motivo or '').strip())
    p.lineas.all().delete()
    LineaProyeccion.objects.bulk_create([LineaProyeccion(proyeccion=p, orden=i, **li) for i, li in enumerate(lineas, start=1)])
    p.monto_directo, p.total, p.version = monto_directo, nuevo_total, p.version + 1
    p.actualizada_por, p.actualizada_en = usuario, timezone.now()
    p.save()
    return p


def dejar_dinero_para_comprar_en_cero(cuenta, usuario, version, motivo=''):
    """Proyección = comprometido de la carga publicada. Sin líneas cambia el monto directo; con líneas agrega (o ajusta)
    una línea de ajuste."""
    carga = cuenta.obra.cargas.filter(estado=Carga.Estado.PUBLICADA).first()
    if not carga:
        raise ErrorProyeccion('La obra no tiene una carga publicada.')
    comprometido = calcular(carga).valor(cuenta.cc, 'comprometido')
    p = proyeccion_de(cuenta)
    lineas = [li for li in _foto_lineas(p) if li['descripcion'] != DESCRIPCION_AJUSTE]
    if not lineas:
        return guardar_proyeccion(cuenta, usuario, comprometido, [], version, motivo)
    falta = comprometido - total_de(0, lineas)
    if abs(falta) > TOL:
        lineas.append(dict(seccion='Ajuste', descripcion=DESCRIPCION_AJUSTE, unidad='gl', cantidad=1, precio_unitario=falta, origen=''))
    return guardar_proyeccion(cuenta, usuario, p.monto_directo, lineas, version, motivo)


# ------------------------------------------------------------------ cierres
@transaction.atomic
def cerrar_periodo(obra, periodo, usuario):
    """Foto del mes: los 13 indicadores y las líneas de proyección de cada cuenta con la carga publicada. No bloquea
    nada: después se sigue proyectando."""
    _exigir_novus(usuario, 'cerrar períodos')
    periodo = _mes(periodo)
    if obra.cierres.filter(periodo=periodo, estado=Cierre.Estado.VIGENTE).exists():
        raise ErrorProyeccion(f'{periodo:%m-%Y} ya está cerrado. Para volver a cerrarlo, primero hay que anular ese cierre.')
    carga = obra.cargas.filter(estado=Carga.Estado.PUBLICADA).first()
    if not carga:
        raise ErrorProyeccion('La obra no tiene una carga publicada.')
    proys = {p.cuenta_id: p for p in Proyeccion.objects.filter(cuenta__obra=obra).prefetch_related('lineas')}
    res = calcular(carga, {p.cuenta.cc: p.total for p in proys.values()} if proys else {})
    cierre = Cierre.objects.create(obra=obra, periodo=periodo, carga=carga, cerrado_por=usuario)
    filas = []
    for cuenta in obra.cuentas.all():
        p = proys.get(cuenta.pk)
        filas.append(CierreCuenta(cierre=cierre, cuenta=cuenta, cc=cuenta.cc, monto_directo=p.monto_directo if p else 0,
                                  lineas=_foto_lineas(p) if p else [], **{c: res.valor(cuenta.cc, c) for c in CAMPOS}))
    CierreCuenta.objects.bulk_create(filas)
    return cierre


@transaction.atomic
def anular_cierre(cierre, usuario, motivo):
    _exigir_novus(usuario, 'anular cierres')
    if not (motivo or '').strip():
        raise ErrorProyeccion('Hay que indicar el motivo de la anulación.')
    if cierre.estado != Cierre.Estado.VIGENTE:
        raise ErrorProyeccion('El cierre ya está anulado.')
    cierre.estado, cierre.anulado_por, cierre.anulado_en, cierre.motivo_anulacion = (
        Cierre.Estado.ANULADO, usuario, timezone.now(), motivo.strip())
    cierre.save(update_fields=['estado', 'anulado_por', 'anulado_en', 'motivo_anulacion'])
    return cierre


# ------------------------------------------------------------------ comentarios
def comentar(cuenta, usuario, texto):
    _exigir_novus(usuario, 'comentar')
    if not (texto or '').strip():
        raise ErrorProyeccion('El comentario está vacío.')
    return Comentario.objects.create(obra=cuenta.obra, cuenta=cuenta, autor=usuario, texto=texto.strip())


@transaction.atomic
def editar_comentario(comentario, usuario, texto):
    _exigir_novus(usuario, 'editar comentarios')
    if not (texto or '').strip():
        raise ErrorProyeccion('El comentario está vacío.')
    if comentario.borrado:
        raise ErrorProyeccion('El comentario está borrado.')
    if texto.strip() == comentario.texto:
        return comentario
    VersionComentario.objects.create(comentario=comentario, texto=comentario.texto, editado_por=usuario)
    comentario.texto, comentario.editado_en = texto.strip(), timezone.now()
    comentario.save(update_fields=['texto', 'editado_en'])
    return comentario


def borrar_comentario(comentario, usuario):
    """Lo oculta; el texto y sus versiones siguen guardados."""
    _exigir_novus(usuario, 'borrar comentarios')
    comentario.borrado, comentario.borrado_por, comentario.borrado_en = True, usuario, timezone.now()
    comentario.save(update_fields=['borrado', 'borrado_por', 'borrado_en'])
    return comentario

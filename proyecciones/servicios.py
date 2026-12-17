"""Acciones sobre proyecciones, cierres, conceptos del resultado y comentarios."""
import ast
import datetime as dt
import operator
import re

from django.db import transaction
from django.utils import timezone

from acceso.permisos import tiene_permiso
from calculo import CAMPOS, calcular
from cargas.models import Carga

from .models import (CambioConcepto, CambioProyeccion, Cierre, CierreCuenta, Comentario, ConceptoResultado, LineaProyeccion,
                     Proyeccion, VersionComentario)

CAMPOS_LINEA = ('seccion', 'descripcion', 'unidad', 'cantidad', 'precio_unitario', 'formula_cantidad', 'formula_precio', 'origen')
CAMPOS_TEXTO = ('seccion', 'descripcion', 'unidad', 'formula_cantidad', 'formula_precio', 'origen')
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


def _formula(f):
    """Cálculo guardado con "=" adelante, como en el Excel; vacío si no hay."""
    f = str(f or '').strip()
    return ('=' + f.lstrip('=')) if f else ''


def _limpiar_lineas(lineas):
    """Líneas listas para guardar. Si una cantidad o precio trae su cálculo, el valor sale del cálculo (lo calcula el
    servidor, no la pantalla)."""
    out = []
    for li in lineas or []:
        d = {c: li.get(c) for c in CAMPOS_LINEA}
        for c in CAMPOS_TEXTO:
            d[c] = str(d[c] or '').strip()
        d['unidad'] = d['unidad'][:30]
        for campo, fc in (('cantidad', 'formula_cantidad'), ('precio_unitario', 'formula_precio')):
            d[fc] = _formula(d[fc])
            if d[fc]:
                d[campo] = evaluar_formula(d[fc])
            else:
                try:
                    d[campo] = float(d[campo] or 0)
                except (TypeError, ValueError):
                    raise ErrorProyeccion('Cantidad y precio unitario deben ser números.')
        out.append(d)
    return out


def es_calculo(texto):
    """"=2,24*41000" o "1.860*3" son cálculos; "1.860", "-5" o "=1500" no."""
    t = str(texto or '').strip().lstrip('=').replace(' ', '')
    return bool(re.search(r'[+\-*/()%]', t.lstrip('+-')))


def valor_y_formula(texto):
    """Lo que el usuario escribió en una celda → (valor, cálculo a guardar o "")."""
    texto = str(texto or '').strip()
    return evaluar_formula(texto), (_formula(texto) if es_calculo(texto) else '')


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
def guardar_proyeccion(cuenta, usuario, monto_directo, lineas, version, motivo='', origen=None, formula_monto=''):
    """Guarda la proyección de una cuenta (monto directo y líneas de la hojita) y deja el cambio en el historial.
    version: la que tenía la proyección cuando el usuario empezó a editar; si otro guardó entremedio, no se pisa.
    formula_monto: el cálculo con que se escribió el monto directo; si viene, el monto sale de él."""
    if origen != CambioProyeccion.Origen.CARGA_INICIAL and not tiene_permiso(usuario, 'proyeccion.editar', cuenta.obra):
        raise ErrorProyeccion('No tienes permiso para editar proyecciones en esta obra.')
    p = proyeccion_de(cuenta)
    p = Proyeccion.objects.select_for_update().get(pk=p.pk)
    if version is not None and p.version != version:
        quien = p.actualizada_por.get_full_name() if p.actualizada_por else 'otro usuario'
        raise ErrorProyeccion(f'{quien} guardó esta proyección mientras la editabas. Recarga para ver su versión antes de guardar.')
    lineas = _limpiar_lineas(lineas)
    formula_monto = _formula(formula_monto)
    monto_directo = evaluar_formula(formula_monto) if formula_monto else float(monto_directo or 0)
    antes = _foto_lineas(p)
    if (antes == lineas and abs(p.monto_directo - monto_directo) <= TOL and p.formula_monto == formula_monto
            and origen != CambioProyeccion.Origen.CARGA_INICIAL):
        return p  # nada cambió
    nuevo_total = total_de(monto_directo, lineas)
    if origen is None:
        origen = CambioProyeccion.Origen.EN_REUNION if usuario.es_novus else CambioProyeccion.Origen.ENTRE_REUNIONES
    CambioProyeccion.objects.create(
        proyeccion=p, usuario=usuario, rol=usuario.rol_visible if usuario else '', origen=origen,
        total_anterior=p.total, total_nuevo=nuevo_total, monto_directo_anterior=p.monto_directo, monto_directo_nuevo=monto_directo,
        formula_monto_anterior=p.formula_monto, formula_monto_nuevo=formula_monto,
        lineas_antes=antes, lineas_despues=lineas, motivo=(motivo or '').strip())
    p.lineas.all().delete()
    LineaProyeccion.objects.bulk_create([LineaProyeccion(proyeccion=p, orden=i, **li) for i, li in enumerate(lineas, start=1)])
    p.monto_directo, p.formula_monto, p.total, p.version = monto_directo, formula_monto, nuevo_total, p.version + 1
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
    conceptos = conceptos_vigentes(obra)
    otros = sum(c['monto'] for c in conceptos)
    cierre = Cierre.objects.create(obra=obra, periodo=periodo, carga=carga, cerrado_por=usuario, venta=res.venta,
                                   proyeccion_total=res.proyeccion_total, resultado=res.resultado_obra,
                                   imprevistos=res.imprevistos_disponibles, conceptos=conceptos, resultado_final=res.resultado_final(otros),
                                   utilidad_empresa=res.utilidad_empresa)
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


# ------------------------------------------------------------------ conceptos del resultado final
_OPERADORES = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
               ast.USub: operator.neg, ast.UAdd: operator.pos}


def evaluar_formula(texto):
    """Monto escrito como número o como cálculo, igual que en el Excel: "412499195", "=1500000000*0.02", "1.200.000*3%".
    Solo números, + − × ÷, paréntesis y %. Punto como separador de miles si hay más de uno o si va seguido de 3 dígitos
    y no hay coma; coma como decimal."""
    t = str(texto or '').strip().lstrip('=').replace(' ', '')
    if not t:
        return 0.0
    t = re.sub(r'(\d+(?:[.,]\d+)*)%', r'(\1/100)', t)

    def numero(m):
        """Cada número a un decimal con punto, validado (la pantalla hace lo mismo en JavaScript: fichas.js)."""
        n = m.group(0)
        if ',' in n:
            n = n.replace('.', '').replace(',', '.')
        elif n.count('.') > 1 or re.fullmatch(r'\d{1,3}(\.\d{3})+', n):
            n = n.replace('.', '')
        if not re.fullmatch(r'\d+(\.\d+)?', n):
            raise ValueError
        return repr(float(n))

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return float(n.value)
        if isinstance(n, ast.BinOp) and type(n.op) in _OPERADORES:
            return _OPERADORES[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPERADORES:
            return _OPERADORES[type(n.op)](ev(n.operand))
        raise ValueError
    try:
        t = re.sub(r'\d[\d.,]*', numero, t)
        if not re.fullmatch(r'[\d.e+\-*/()]+', t):
            raise ValueError
        resultado = float(ev(ast.parse(t, mode='eval')))
        if resultado != resultado or resultado in (float('inf'), float('-inf')):
            raise ValueError
        return resultado
    except (SyntaxError, ValueError, ZeroDivisionError, TypeError, OverflowError):
        raise ErrorProyeccion(f'No entiendo el cálculo "{texto}": usa números, + − * / ( ) y %.')


def conceptos_vigentes(obra):
    return [dict(nombre=c.nombre, formula=c.formula, monto=c.monto) for c in obra.conceptos_resultado.filter(activo=True)]


@transaction.atomic
def guardar_concepto(obra, usuario, nombre, formula, concepto=None, motivo=''):
    """Crea o edita un concepto del resultado final (solo Novus), con historial."""
    _exigir_novus(usuario, 'editar los conceptos del resultado')
    nombre = (nombre or '').strip()
    if not nombre:
        raise ErrorProyeccion('El concepto necesita un nombre.')
    monto = evaluar_formula(formula)
    formula = str(formula or '').strip()
    if concepto is None:
        concepto = ConceptoResultado(obra=obra, orden=obra.conceptos_resultado.count() + 1)
        antes = (None, '')
    else:
        antes = (concepto.monto, concepto.formula)
        if (concepto.nombre, concepto.formula, concepto.activo) == (nombre, formula, True):
            return concepto
    concepto.nombre, concepto.formula, concepto.monto, concepto.activo = nombre, formula, monto, True
    concepto.actualizado_por, concepto.actualizado_en = usuario, timezone.now()
    concepto.save()
    CambioConcepto.objects.create(concepto=concepto, usuario=usuario, nombre=nombre, monto_anterior=antes[0], formula_anterior=antes[1],
                                  monto_nuevo=monto, formula_nueva=formula, motivo=(motivo or '').strip())
    return concepto


@transaction.atomic
def quitar_concepto(concepto, usuario, motivo=''):
    _exigir_novus(usuario, 'editar los conceptos del resultado')
    concepto.activo = False
    concepto.actualizado_por, concepto.actualizado_en = usuario, timezone.now()
    concepto.save()
    CambioConcepto.objects.create(concepto=concepto, usuario=usuario, nombre=concepto.nombre, monto_anterior=concepto.monto,
                                  formula_anterior=concepto.formula, monto_nuevo=None, formula_nueva='', motivo=(motivo or '').strip())


def resultado_final(obra, resultado_calculo):
    """Resultado final de la obra con un cálculo ya hecho (calcular(carga, vigentes(obra)))."""
    return resultado_calculo.resultado_final(sum(c['monto'] for c in conceptos_vigentes(obra)))


# ------------------------------------------------------------------ comentarios
def comentar(cuenta, usuario, texto):
    _exigir_novus(usuario, 'comentar')
    if not (texto or '').strip():
        raise ErrorProyeccion('El comentario está vacío.')
    return Comentario.objects.create(obra=cuenta.obra, cuenta=cuenta, autor=usuario, texto=texto.strip())


def comentar_obra(obra, periodo, usuario, texto):
    """Comentario de la obra completa para un mes (principales variaciones, notas de la reunión)."""
    _exigir_novus(usuario, 'comentar')
    if not (texto or '').strip():
        raise ErrorProyeccion('El comentario está vacío.')
    return Comentario.objects.create(obra=obra, cuenta=None, periodo=_mes(periodo), autor=usuario, texto=texto.strip())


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

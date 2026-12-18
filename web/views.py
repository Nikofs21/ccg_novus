import datetime as dt
import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from acceso.permisos import obras_visibles, tiene_permiso
from obras.models import Cuenta, Obra
from proyecciones import servicios as sp
from proyecciones.models import Comentario

from . import datos, ficha as fd, graficos

# Columnas de la tabla de cuentas: (clave, título, visible por defecto)
COLUMNAS = [
    ('presupuesto', 'Presupuesto', True), ('reajuste', 'Reajuste', False), ('adicionales', 'Adicionales', False),
    ('ganado', 'Ganado', False), ('ejecutado', 'Ejecutado', False), ('gastado', 'Gastado', True),
    ('oc_x_recibir', 'OC por recibir', True), ('sub_x_ejecutar', 'SC por ejecutar', True), ('comprometido', 'Comprometido', True),
    ('stock', 'Stock', False), ('proyeccion', 'Proyección', True), ('delta', 'Δ cierre ant.', True),
    ('dinero_para_comprar', 'Dinero p/ comprar', True), ('resultado', 'Resultado', True),
    ('cf', 'CF', True), ('fr', 'FR', True), ('fd', 'FD', True),
]
FACTORES = ('cf', 'fr', 'fd')  # factor de costo, de rendimiento y de desviación (datos.factores)
ALERTAS = {'neg': 'Comprometido mayor que proyección', 'low': 'Subcontrato con saldo bajo', 'chg': 'Proyección distinta al último cierre'}


def _obra(request, obra_id):
    obra = get_object_or_404(Obra.objects.select_related('empresa'), pk=obra_id)
    if not tiene_permiso(request.user, 'obra.ver', obra):
        raise PermissionDenied
    return obra


def _base(request, obra, seccion):
    carga = datos.carga_visible(obra, request.user, request.GET.get('carga'))
    ctx = dict(obra=obra, seccion=seccion, carga=carga,
               borradores=datos.borradores(obra) if request.user.es_novus else [])
    if carga:
        ctx['f'] = datos.foto(obra, carga)
    return ctx


@login_required
def inicio(request):
    obras = []
    for obra in obras_visibles(request.user).select_related('empresa').order_by('empresa__nombre', 'codigo'):
        carga = datos.carga_visible(obra, request.user)
        obras.append(dict(obra=obra, carga=carga, f=datos.foto(obra, carga) if carga else None))
    return render(request, 'web/inicio.html', {'obras': obras, 'seccion': 'inicio'})


@login_required
def resumen(request, obra_id):
    obra = _obra(request, obra_id)
    ctx = _base(request, obra, 'resumen')
    f = ctx.get('f')
    if f:
        meses = datos.ganado_gastado_mensual(f.carga, f.res)
        top, n_cambios, total_cambios = datos.cambios_desde_cierre(f)
        serie = datos.resultado_por_cierre(obra, f)
        modo = 'acum' if request.GET.get('grafico') == 'acum' else 'mes'
        gangas, previo = datos.serie_gangas(obra, f, meses)
        # utilidad de la empresa: obras con contrato en UF, si la empresa la tiene activada
        empresa = obra.empresa.nombre if obra.empresa.muestra_utilidad and f.res.utilidad_empresa is not None else None
        ctx.update(
            modo=modo, empresa_utilidad=empresa,
            # los dos se arman de una vez: Mensual/Acumulado cambia cuál se ve sin recargar la página
            grafico_mes=graficos.barras_ganado_gastado(gangas, empresa),
            grafico_acum=graficos.linea_acumulada(gangas, empresa),
            grafico_seguimiento=graficos.seguimiento_utilidades(gangas, empresa),
            gastos_previos=previo, primer_mes=gangas[0].mes if gangas else None,
            hay_ganado=any(g for _, g, _ in meses),
            gan_gas=sum(g - s for _, g, s in meses),
            top_cambios=top, n_cambios=n_cambios, total_cambios=total_cambios,
            neg=sorted(f.alertas('neg'), key=lambda x: x.valores['dinero_para_comprar']),
            low=f.alertas('low'),
            serie_resultado=graficos.barras_resultado(serie), primer_cierre=serie[0][0], n_cierres=len(serie) - 1,
            comentarios=Comentario.objects.filter(obra=obra, cuenta=None, borrado=False).order_by('-periodo', '-creado_en')[:3],
            utilidad=f.res.utilidad_presupuesto if f.res.utilidad else None,
        )
    return render(request, 'web/resumen.html', ctx)


@login_required
def cuentas(request, obra_id):
    obra = _obra(request, obra_id)
    ctx = _base(request, obra, 'cuentas')
    f = ctx.get('f')
    if f:
        q = request.GET.get('q', '').strip().lower()
        fam = request.GET.get('fam', '')
        alerta = request.GET.get('alerta', '')
        filas = [x for x in f.filas if not x.utilidad]
        if q:
            filas = [x for x in filas if q in x.cc.lower() or q in (x.nombre or '').lower()]
        if fam:
            filas = [x for x in filas if x.familia == fam]
        if alerta in ALERTAS:
            filas = [x for x in filas if alerta in x.alertas]
        grupos = []
        for x in filas:
            if not grupos or grupos[-1]['familia'] != x.familia:
                grupos.append(dict(familia=x.familia, filas=[], sub={k: 0.0 for k, _, _ in COLUMNAS if k not in FACTORES}))
            grupos[-1]['filas'].append(x)
            for k in grupos[-1]['sub']:
                grupos[-1]['sub'][k] += (x.delta or 0) if k == 'delta' else x.valores[k]
        for g in grupos:
            g['factores'] = datos.factores(g['sub'])
        ctx.update(grupos=grupos, columnas=COLUMNAS, factores=FACTORES, alertas=ALERTAS, q=request.GET.get('q', ''), fam=fam, alerta=alerta,
                   familias=[t['nombre'] for t in f.familias], n_filas=len(filas),
                   conteo={k: len(f.alertas(k)) for k in ALERTAS})
    return render(request, 'web/cuentas.html', ctx)


# ------------------------------------------------------------------ ficha de cuenta
def _cuenta(obra, cc):
    cuenta = Cuenta.objects.filter(obra=obra, cc=cc).first()
    if not cuenta:
        raise Http404('La cuenta no existe en esta obra.')
    return cuenta


def _url_ficha(obra, cuenta, request=None):
    url = reverse('ficha', args=[obra.pk, cuenta.cc])
    carga = request.GET.get('carga') or request.POST.get('carga') if request else None
    return url + (f'?carga={carga}' if carga else '')


@login_required
def ficha(request, obra_id, cc):
    obra = _obra(request, obra_id)
    cuenta = _cuenta(obra, cc)
    ctx = _base(request, obra, 'cuentas')
    f = ctx.get('f')
    puede_editar = tiene_permiso(request.user, 'proyeccion.editar', obra)
    ver_detalle = tiene_permiso(request.user, 'detalle.ver', obra)
    ver_historial = tiene_permiso(request.user, 'historial.ver', obra)
    proyeccion, lineas, version = fd.hojita(cuenta)
    ctx.update(cuenta=cuenta, puede_editar=puede_editar, ver_detalle=ver_detalle, ver_historial=ver_historial,
               proyeccion=proyeccion, lineas=lineas, version=version, secciones=fd.secciones(lineas),
               monto_directo=proyeccion.monto_directo if proyeccion else 0.0,
               formula_monto=proyeccion.formula_monto if proyeccion else '',
               total_guardado=proyeccion.total if proyeccion else 0.0,
               comentarios=fd.comentarios(cuenta), historial=fd.historial(proyeccion) if ver_historial else [],
               descripcion_ajuste=sp.DESCRIPCION_AJUSTE)
    if f:
        fila = next((x for x in f.filas if x.cc == cc), None)
        visibles = [x for x in f.filas if not x.utilidad] or f.filas
        i = next((k for k, x in enumerate(visibles) if x.cc == cc), None)
        v = fila.valores if fila else {c: 0.0 for c in datos.CAMPOS}
        lista_partidas = fd.partidas(f.carga, cc)
        adic = fd.adicionales(f.carga, cc)
        ajs = fd.ajustes(f.carga, cc)
        scs = fd.subcontratos(f.carga, cc)
        ocs, ocs_recibidas = fd.ordenes(f.carga, cc)
        ctx.update(
            fila=fila, v=v, venta=v['presupuesto'] + v['reajuste'] + v['adicionales'],
            anterior=visibles[i - 1] if i else None, siguiente=visibles[i + 1] if i is not None and i + 1 < len(visibles) else None,
            arbol=fd.arbol_partidas(lista_partidas), n_partidas=len(lista_partidas),
            suma_partidas=sum(p.total for p in lista_partidas), agrupadas=any(p.nombre for p in lista_partidas),
            adicionales=adic, ajustes=ajs, ajuste_presupuesto=sum(a['monto'] or 0 for a in ajs if a['campo'] == 'presupuesto'),
            subcontratos=scs, ordenes=ocs, ocs_recibidas=ocs_recibidas,
            ajustes_comprometido=[a for a in ajs if a['campo'] in ('sub_x_ejecutar', 'oc_x_recibir', 'gasto')],
            gasto_mensual=fd.gasto_mensual(f.res, cc), cierres=fd.cierres(obra, cc, v['proyeccion']),
            proy_cierre=fila.valores['proyeccion'] - fila.delta if fila and fila.delta is not None else None,
            traspasar=puede_editar and not fd.es_mano_de_obra(cc) and any(i['presupuesto'] for p in lista_partidas for i in p.insumos),
        )
        ctx['datos_hojita'] = dict(
            url=reverse('guardar_proyeccion', args=[obra.pk, cuenta.cc]), version=version, puede_editar=puede_editar,
            lineas=[{k: li[k] for k in ('seccion', 'descripcion', 'unidad', 'cantidad', 'precio_unitario', 'formula_cantidad',
                                        'formula_precio', 'origen')} for li in lineas],
            # "Traspasar a la hojita": insumos del presupuesto (no en cuentas de mano de obra)
            insumos=[] if fd.es_mano_de_obra(cc) else fd.insumos_para_hojita(lista_partidas),
            monto_directo=ctx['monto_directo'], formula_monto=ctx['formula_monto'], total_guardado=ctx['total_guardado'],
            comprometido=v['comprometido'], venta=ctx['venta'], proy_cierre=ctx['proy_cierre'],
            descripcion_ajuste=sp.DESCRIPCION_AJUSTE)
    for h in ctx['historial']:
        h.lados = [('Antes', h.lineas_antes, h.monto_directo_anterior, h.formula_monto_anterior),
                   ('Después', h.lineas_despues, h.monto_directo_nuevo, h.formula_monto_nuevo)]
    return render(request, 'web/ficha.html', ctx)


def _celda(c, donde):
    """(valor, cálculo) de una cantidad, precio o monto enviados por la pantalla. Si trae cálculo, el valor lo calcula el
    servidor y debe ser el mismo que mostró la pantalla."""
    c = c or {}
    formula = str(c.get('formula') or '').strip()
    try:
        valor_pantalla = float(c.get('valor') or 0)
    except (TypeError, ValueError):
        raise sp.ErrorProyeccion(f'{donde}: el valor no es un número.')
    if not formula:
        return valor_pantalla, ''
    try:
        valor = sp.evaluar_formula(formula)
    except sp.ErrorProyeccion as e:
        raise sp.ErrorProyeccion(f'{donde}: {e}')
    if abs(valor - valor_pantalla) > 1e-9 * max(1.0, abs(valor)):
        raise sp.ErrorProyeccion(f'{donde}: el cálculo {formula} da {valor:,.4f} y la pantalla mostraba {valor_pantalla:,.4f}. '
                                 f'No se guardó nada; recarga la página.')
    return valor, formula


@login_required
@require_POST
def guardar_proyeccion(request, obra_id, cc):
    """Recibe la hojita (o el monto directo) como JSON, recalcula todo en el servidor y solo guarda si cada total
    coincide con lo que se veía en pantalla: nunca queda guardado un número distinto del que vio el usuario."""
    obra = _obra(request, obra_id)
    cuenta = _cuenta(obra, cc)
    try:
        d = json.loads(request.body or b'{}')
        lineas, suma = [], 0.0
        for n, li in enumerate(d.get('lineas') or [], start=1):
            q, fq = _celda(li.get('cantidad'), f'Línea {n}, cantidad')
            p, fp = _celda(li.get('precio'), f'Línea {n}, precio')
            total = q * p
            if abs(total - float(li.get('total') or 0)) > sp.TOL:
                raise sp.ErrorProyeccion(f'Línea {n}: el total da {total:,.0f} y la pantalla mostraba {float(li.get("total") or 0):,.0f}. '
                                         f'No se guardó nada; recarga la página.')
            suma += total
            lineas.append(dict(seccion=li.get('seccion'), descripcion=li.get('descripcion'), unidad=li.get('unidad'), cantidad=q,
                               precio_unitario=p, formula_cantidad=fq, formula_precio=fp, origen=li.get('origen') or ''))
        if lineas:
            monto, formula_monto = 0.0, ''
        else:
            monto, formula_monto = _celda(d.get('monto'), 'Monto directo')
            suma = monto
        if abs(suma - float(d.get('total') or 0)) > sp.TOL:
            raise sp.ErrorProyeccion(f'La proyección da {suma:,.0f} y la pantalla mostraba {float(d.get("total") or 0):,.0f}. '
                                     f'No se guardó nada; recarga la página.')
        version = int(d.get('version') or 0)
        p = sp.guardar_proyeccion(cuenta, request.user, monto, lineas, version, motivo=d.get('motivo') or '', formula_monto=formula_monto)
    except sp.ErrorProyeccion as e:
        return JsonResponse({'error': str(e)}, status=400)
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'error': 'Los datos enviados no son válidos. No se guardó nada; recarga la página.'}, status=400)
    if abs(p.total - suma) > sp.TOL:  # no debería pasar: el servicio calcula lo mismo
        return JsonResponse({'error': 'El total guardado no coincide con el de la pantalla: avísale a Novus.'}, status=500)
    messages.success(request, f'Proyección guardada: ${p.total:,.0f}'.replace(',', '.'))
    return JsonResponse({'ok': True, 'total': p.total, 'version': p.version})


@login_required
def gastos_mes(request, obra_id, cc):
    obra = _obra(request, obra_id)
    if not tiene_permiso(request.user, 'detalle.ver', obra):
        raise PermissionDenied
    _cuenta(obra, cc)
    carga = datos.carga_visible(obra, request.user, request.GET.get('carga'))
    if not carga:
        raise Http404
    m = request.GET.get('mes', '')
    try:
        periodo = dt.date(int(m[:4]), int(m[5:7]), 1) if m else None
    except ValueError:
        raise Http404
    gastos, ajs = fd.gastos_del_mes(carga, cc, periodo)
    total = sum(g.monto or 0 for g in gastos) + sum(a.monto or 0 for a in ajs)
    return render(request, 'web/_gastos_mes.html', dict(gastos=gastos, ajustes=ajs, periodo=periodo, total=total))


@login_required
@require_POST
def comentario(request, obra_id, cc):
    """Comentar, editar o borrar (solo Novus; el servicio lo verifica)."""
    obra = _obra(request, obra_id)
    cuenta = _cuenta(obra, cc)
    accion, texto = request.POST.get('accion'), request.POST.get('texto', '')
    try:
        if accion == 'nuevo':
            sp.comentar(cuenta, request.user, texto)
        else:
            c = get_object_or_404(Comentario, pk=request.POST.get('id'), cuenta=cuenta)
            if accion == 'editar':
                sp.editar_comentario(c, request.user, texto)
            elif accion == 'borrar':
                sp.borrar_comentario(c, request.user)
    except sp.ErrorProyeccion as e:
        messages.error(request, str(e))
    return redirect(_url_ficha(obra, cuenta, request) + '#comentarios')

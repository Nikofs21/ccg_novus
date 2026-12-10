from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render

from acceso.permisos import obras_visibles, tiene_permiso
from obras.models import Obra
from proyecciones.models import Comentario

from . import datos, graficos

# Columnas de la tabla de cuentas: (clave, título, visible por defecto)
COLUMNAS = [
    ('presupuesto', 'Presupuesto', True), ('reajuste', 'Reajuste', False), ('adicionales', 'Adicionales', False),
    ('ganado', 'Ganado', False), ('ejecutado', 'Ejecutado', False), ('gastado', 'Gastado', True),
    ('oc_x_recibir', 'OC por recibir', True), ('sub_x_ejecutar', 'SC por ejecutar', True), ('comprometido', 'Comprometido', True),
    ('stock', 'Stock', False), ('proyeccion', 'Proyección', True), ('delta', 'Δ cierre ant.', True),
    ('dinero_para_comprar', 'Dinero p/ comprar', True), ('resultado', 'Resultado', True),
]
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
        ctx.update(
            modo=modo,
            grafico=graficos.linea_acumulada(meses) if modo == 'acum' else graficos.barras_ganado_gastado(meses),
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
                grupos.append(dict(familia=x.familia, filas=[], sub={k: 0.0 for k, _, _ in COLUMNAS}))
            grupos[-1]['filas'].append(x)
            for k, _, _ in COLUMNAS:
                grupos[-1]['sub'][k] += (x.delta or 0) if k == 'delta' else x.valores[k]
        ctx.update(grupos=grupos, columnas=COLUMNAS, alertas=ALERTAS, q=request.GET.get('q', ''), fam=fam, alerta=alerta,
                   familias=[t['nombre'] for t in f.familias], n_filas=len(filas),
                   conteo={k: len(f.alertas(k)) for k in ALERTAS})
    return render(request, 'web/cuentas.html', ctx)

"""Carga inicial de una obra existente (una sola vez): trae las proyecciones del CCG a la web. Desde ahí la proyección
vive en la web; las cargas siguientes no la tocan. Las obras nuevas no tienen carga inicial: sus proyecciones nacen en
la web.

Hojas (docs/formato-carga-v1.md → Archivo de carga inicial):
- proyecciones_historicas: cc · periodo · proyeccion · vigente. La columna vigente es la proyección de hoy; cada mes
  anterior se guarda como un cierre histórico (solo proyecciones).
- proyeccion_lineas: cc · origen · seccion · descripcion · unidad · cantidad · precio_unitario · total.
  Solo las hojitas (hojas de la cuenta en el CCG) entran como líneas. El valor solo ("valor del CCG") y la suma escrita en la
  celda (=58174850+5000000, sin descripción: no es detalle) entran como monto directo; la fórmula queda en el historial.
"""
import collections

from django.db import transaction

from cargas.importador import Resultado, a_cuenta, a_fecha, a_numero, a_texto, leer_libro, lista, pesos
from cargas.models import Carga

from .models import CambioProyeccion, Cierre, CierreCuenta, Proyeccion
from .servicios import guardar_proyeccion

ORIGEN_VALOR, ORIGEN_SUMA = 'valor del CCG', 'suma escrita en CCG'  # entran como monto directo
TOL = 1.0


def _numero(x):
    return str(int(x)) if float(x).is_integer() else f'{x:.2f}'


def _filas(hojas, hoja, val, requeridas):
    enc, filas = hojas.get(hoja, ([], []))
    if hoja not in hojas:
        val.append(('bloquea', hoja, f'falta la hoja "{hoja}"'))
        return []
    faltan = [c for c in requeridas if c not in enc]
    if faltan and filas:
        val.append(('bloquea', hoja, f'faltan columnas obligatorias: {", ".join(faltan)}'))
        return []
    return [{c: (r[i] if i < len(r) else None) for i, c in enumerate(enc) if c} for _, r in filas]


def importar_carga_inicial(archivo, obra, usuario):
    val = []
    if not (usuario and usuario.es_novus):
        return Resultado(None, [('bloquea', '', 'Solo Novus puede subir la carga inicial.')])
    if not obra.cargas.filter(estado=Carga.Estado.PUBLICADA).exists():
        val.append(('bloquea', '', 'la obra todavía no tiene una carga publicada: primero hay que publicar una carga '
                                   '(las proyecciones se cuelgan de sus cuentas)'))
    if Proyeccion.objects.filter(cuenta__obra=obra).exists() or obra.cierres.filter(historico=True).exists():
        val.append(('bloquea', '', 'la obra ya tiene proyecciones en la web: la carga inicial se sube una sola vez'))
    try:
        hojas = leer_libro(archivo)
    except Exception as e:
        return Resultado(None, val + [('bloquea', '', f'no se pudo leer el archivo como Excel (.xlsx): {e}')])
    historicas = _filas(hojas, 'proyecciones_historicas', val, ('cc', 'periodo', 'proyeccion', 'vigente'))
    lineas = _filas(hojas, 'proyeccion_lineas', val, ('cc', 'origen', 'cantidad', 'precio_unitario', 'total'))
    if any(v[0] == 'bloquea' for v in val):
        return Resultado(None, val)

    cuentas = {c.cc: c for c in obra.cuentas.all()}
    vigente, por_mes, malos = collections.defaultdict(float), collections.defaultdict(dict), []
    for i, d in enumerate(historicas, start=2):
        try:
            cc, periodo, monto = a_cuenta(d['cc']), a_fecha(d['periodo']), a_numero(d['proyeccion']) or 0
        except ValueError:
            malos.append(i)
            continue
        if a_texto(d['vigente']).lower() in ('sí', 'si'):
            vigente[cc] += monto
        elif periodo:
            por_mes[periodo.replace(day=1)][cc] = por_mes[periodo.replace(day=1)].get(cc, 0) + monto
    detalle, directo, sumas = collections.defaultdict(list), collections.defaultdict(float), collections.defaultdict(list)
    for i, d in enumerate(lineas, start=2):
        try:
            cc = a_cuenta(d['cc'])
            li = dict(seccion=a_texto(d.get('seccion')), descripcion=a_texto(d.get('descripcion')), unidad=a_texto(d.get('unidad'))[:30],
                      cantidad=a_numero(d['cantidad']) or 0, precio_unitario=a_numero(d['precio_unitario']) or 0, origen=a_texto(d['origen']))
        except ValueError:
            malos.append(f'líneas {i}')
            continue
        if li['origen'] in (ORIGEN_VALOR, ORIGEN_SUMA):
            directo[cc] += li['cantidad'] * li['precio_unitario']
            if li['origen'] == ORIGEN_SUMA:
                sumas[cc].append(li['cantidad'] * li['precio_unitario'])
        else:
            detalle[cc].append(li)
    if malos:
        val.append(('bloquea', '', f'valores que no son número o fecha en las filas {lista(malos)}'))
    todas = set(vigente) | set(detalle) | set(directo) | {cc for m in por_mes.values() for cc in m}
    fuera = sorted(cc for cc in todas if cc not in cuentas)
    if fuera:
        val.append(('bloquea', '', f'{len(fuera)} cuentas que no existen en la obra: {lista(fuera)}'))
    descuadre = [f'{cc} (CCG {pesos(vigente.get(cc, 0))}, detalle {pesos(directo.get(cc, 0) + sum(x["cantidad"] * x["precio_unitario"] for x in detalle.get(cc, [])))})'
                 for cc in sorted(todas)
                 if abs(vigente.get(cc, 0) - directo.get(cc, 0) - sum(x['cantidad'] * x['precio_unitario'] for x in detalle.get(cc, []))) > TOL]
    if descuadre:
        val.append(('bloquea', 'proyeccion_lineas', f'{len(descuadre)} cuentas cuyo detalle no suma la proyección vigente: {lista(descuadre)}'))
    mixtas = sorted(cc for cc in directo if cc in detalle)
    if mixtas:
        val.append(('bloquea', 'proyeccion_lineas', f'cuentas con monto directo y líneas a la vez: {lista(mixtas)}'))
    if any(v[0] == 'bloquea' for v in val):
        return Resultado(None, val)

    with transaction.atomic():
        for cc in sorted(set(vigente) | set(detalle) | set(directo)):
            motivo = 'Proyección traída del CCG'
            if cc in sumas:
                motivo += ' (suma escrita en la celda: =' + '+'.join(_numero(x) for x in sumas[cc]) + ')'
            guardar_proyeccion(cuentas[cc], usuario, directo.get(cc, 0), detalle.get(cc, []), None,
                               motivo=motivo, origen=CambioProyeccion.Origen.CARGA_INICIAL)
        for periodo, montos in sorted(por_mes.items()):
            cierre = Cierre.objects.create(obra=obra, periodo=periodo, historico=True, cerrado_por=usuario)
            CierreCuenta.objects.bulk_create([CierreCuenta(cierre=cierre, cuenta=cuentas[cc], cc=cc, proyeccion=m)
                                              for cc, m in montos.items()])
    val.append(('info', '', f'{len(set(vigente) | set(detalle) | set(directo))} proyecciones creadas '
                            f'({len(detalle)} con hojita, el resto con monto directo) y {len(por_mes)} cierres históricos'))
    return Resultado(obra.cargas.filter(estado=Carga.Estado.PUBLICADA).first(), val)

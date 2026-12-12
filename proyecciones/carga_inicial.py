"""Carga inicial de una obra existente (una sola vez): trae las proyecciones del CCG a la web. Desde ahí la proyección
vive en la web; las cargas siguientes no la tocan. Las obras nuevas no tienen carga inicial: sus proyecciones nacen en
la web.

Hojas (docs/formato-carga-v1.md → Archivo de carga inicial):
- proyecciones_historicas: cc · periodo · proyeccion · vigente. La columna vigente es la proyección de hoy; cada mes
  anterior se guarda como un cierre histórico (solo proyecciones).
- proyeccion_lineas: cc · origen · seccion · descripcion · unidad · cantidad · precio_unitario · total.
- resumen_mensual (opcional, obras con hoja RESUMEN): periodo · orden · concepto · tipo · monto · formula (sin "="). Los meses
  anteriores al vigente quedan en los cierres históricos; los "otros" conceptos del mes vigente pasan a ser los conceptos
  del resultado de la obra en la web. Si el RESUMEN suma algo que la web calcula distinto (venta con proformas,
  imprevistos con reajuste), se agrega un concepto "Diferencia …" para que el resultado final quede igual al Excel.
- comentarios_obra (opcional): periodo · texto → comentarios de obra de cada mes.
  Solo las hojitas (hojas de la cuenta en el CCG) entran como líneas. El valor solo ("valor del CCG") y la suma escrita en la
  celda (=58174850+5000000, sin descripción: no es detalle) entran como monto directo; la fórmula queda en el historial.
"""
import collections

from django.db import transaction

from calculo import calcular
from cargas.importador import Resultado, a_cuenta, a_fecha, a_numero, a_texto, leer_libro, lista, pesos
from cargas.models import Carga

from .models import CambioProyeccion, Cierre, CierreCuenta, Comentario, Proyeccion
from .servicios import ErrorProyeccion, evaluar_formula, guardar_concepto, guardar_proyeccion, vigentes

TOL_RESUMEN = 1000.0  # diferencias de redondeo del RESUMEN (montos de miles de millones)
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
    resumen = _filas(hojas, 'resumen_mensual', [], ('periodo', 'concepto', 'tipo', 'monto')) if 'resumen_mensual' in hojas else []
    comentarios = _filas(hojas, 'comentarios_obra', [], ('periodo', 'texto')) if 'comentarios_obra' in hojas else []
    if any(v[0] == 'bloquea' for v in val):
        return Resultado(None, val)

    cuentas = {c.cc: c for c in obra.cuentas.all()}
    vigente, por_mes, malos, mes_vigente = collections.defaultdict(float), collections.defaultdict(dict), [], None
    for i, d in enumerate(historicas, start=2):
        try:
            cc, periodo, monto = a_cuenta(d['cc']), a_fecha(d['periodo']), a_numero(d['proyeccion']) or 0
        except ValueError:
            malos.append(i)
            continue
        if a_texto(d['vigente']).lower() in ('sí', 'si'):
            vigente[cc] += monto
            mes_vigente = periodo.replace(day=1) if periodo else mes_vigente
        elif periodo:
            por_mes[periodo.replace(day=1)][cc] = por_mes[periodo.replace(day=1)].get(cc, 0) + monto
    detalle, directo, sumas = collections.defaultdict(list), collections.defaultdict(float), collections.defaultdict(list)
    formulas_descartadas = []
    for i, d in enumerate(lineas, start=2):
        try:
            cc = a_cuenta(d['cc'])
            li = dict(seccion=a_texto(d.get('seccion')), descripcion=a_texto(d.get('descripcion')), unidad=a_texto(d.get('unidad'))[:30],
                      cantidad=a_numero(d['cantidad']) or 0, precio_unitario=a_numero(d['precio_unitario']) or 0, origen=a_texto(d['origen']))
        except ValueError:
            malos.append(f'líneas {i}')
            continue
        for campo, fc in (('cantidad', 'formula_cantidad'), ('precio_unitario', 'formula_precio')):
            li[fc] = _formula_que_calza(d.get(fc), li[campo], f'{cc} fila {i}', formulas_descartadas)
        if li['origen'] in (ORIGEN_VALOR, ORIGEN_SUMA):
            directo[cc] += li['cantidad'] * li['precio_unitario']
            if li['origen'] == ORIGEN_SUMA:
                sumas[cc].append(li['cantidad'] * li['precio_unitario'])
        else:
            detalle[cc].append(li)
    if malos:
        val.append(('bloquea', '', f'valores que no son número o fecha en las filas {lista(malos)}'))
    if formulas_descartadas:
        val.append(('aviso', 'proyeccion_lineas', f'{len(formulas_descartadas)} cálculos que no dan el valor de la celda; la línea entra '
                                                  f'con el valor, sin el cálculo: {lista(formulas_descartadas)}'))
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
    res_mes = collections.defaultdict(list)
    for i, d in enumerate(resumen, start=2):
        try:
            res_mes[a_fecha(d['periodo']).replace(day=1)].append(dict(concepto=a_texto(d['concepto']), tipo=a_texto(d['tipo']),
                                                                       monto=a_numero(d['monto']) or 0, formula=_con_igual(a_texto(d.get('formula')))))
        except (ValueError, AttributeError):
            malos.append(f'resumen {i}')
    if malos:
        val.append(('bloquea', '', f'valores que no son número o fecha en las filas {lista(malos)}'))
    if any(v[0] == 'bloquea' for v in val):
        return Resultado(None, val)

    with transaction.atomic():
        for cc in sorted(set(vigente) | set(detalle) | set(directo)):
            motivo = 'Proyección traída del CCG'
            formula = ''
            if cc in sumas:
                motivo += ' (suma escrita en la celda: =' + '+'.join(_numero(x) for x in sumas[cc]) + ')'
                formula = _formula_que_calza(_suma_como_formula(sumas[cc]), directo[cc], cc, [])
            guardar_proyeccion(cuentas[cc], usuario, directo.get(cc, 0), detalle.get(cc, []), None,
                               motivo=motivo, origen=CambioProyeccion.Origen.CARGA_INICIAL, formula_monto=formula)
        cierres = {}
        for periodo, montos in sorted(por_mes.items()):
            cierres[periodo] = cierre = Cierre.objects.create(obra=obra, periodo=periodo, historico=True, cerrado_por=usuario)
            CierreCuenta.objects.bulk_create([CierreCuenta(cierre=cierre, cuenta=cuentas[cc], cc=cc, proyeccion=m)
                                              for cc, m in montos.items()])
        vig_res = res_mes.get(mes_vigente) or (res_mes[max(res_mes)] if res_mes else None)
        for periodo, filas in sorted(res_mes.items()):
            if filas is vig_res:
                continue
            cierre = cierres.get(periodo) or Cierre.objects.create(obra=obra, periodo=periodo, historico=True, cerrado_por=usuario)
            _totales_resumen(cierre, filas)
        if vig_res:
            _conceptos_vigentes(obra, usuario, vig_res, val)
        Comentario.objects.bulk_create([Comentario(obra=obra, cuenta=None, periodo=a_fecha(d['periodo']).replace(day=1), autor=usuario,
                                                   texto=a_texto(d['texto'])) for d in comentarios if a_texto(d.get('texto'))])
        n_historicos = obra.cierres.filter(historico=True).count()
    val.append(('info', '', f'{len(set(vigente) | set(detalle) | set(directo))} proyecciones creadas '
                            f'({len(detalle)} con hojita, el resto con monto directo), {n_historicos} cierres históricos'
                            f'{", resultado de cada mes" if res_mes else ""}{f" y {len(comentarios)} comentarios de obra" if comentarios else ""}'))
    return Resultado(obra.cargas.filter(estado=Carga.Estado.PUBLICADA).first(), val)


def _monto(filas, tipo):
    return sum(f['monto'] for f in filas if f['tipo'] == tipo)


def _totales_resumen(cierre, filas):
    """Cierre histórico con el resultado del mes tal como estaba en el RESUMEN."""
    cierre.venta, cierre.proyeccion_total, cierre.resultado = _monto(filas, 'venta'), _monto(filas, 'gastos'), _monto(filas, 'resultado')
    cierre.imprevistos, cierre.resultado_final = _monto(filas, 'imprevistos'), _monto(filas, 'resultado_final')
    cierre.conceptos = [dict(nombre=f['concepto'], formula=f['formula'], monto=f['monto']) for f in filas if f['tipo'] == 'otro']
    cierre.save()


def _conceptos_vigentes(obra, usuario, filas, val):
    """Los "otros" conceptos del mes vigente del RESUMEN pasan a ser los conceptos del resultado en la web. Si la venta,
    los gastos o los imprevistos del RESUMEN difieren de lo que calcula la web, la diferencia queda como concepto
    aparte (a la vista, para que Novus la revise o la reemplace por conceptos con nombre)."""
    carga = obra.cargas.filter(estado=Carga.Estado.PUBLICADA).first()
    web = calcular(carga, vigentes(obra))
    motivo = 'Traído de la hoja RESUMEN del CCG'
    for f in filas:
        if f['tipo'] == 'otro':
            guardar_concepto(obra, usuario, f['concepto'], f['formula'] or _texto_monto(f['monto']), motivo=motivo)
    for nombre, excel, calculado in (('Diferencia de venta con el RESUMEN', _monto(filas, 'venta'), web.venta),
                                     ('Diferencia de gastos con el RESUMEN', -_monto(filas, 'gastos'), -web.proyeccion_total),
                                     ('Diferencia de imprevistos con el RESUMEN', _monto(filas, 'imprevistos'), web.imprevistos_disponibles)):
        if abs(excel - calculado) > TOL_RESUMEN:
            guardar_concepto(obra, usuario, nombre, _texto_monto(excel - calculado), motivo=motivo + ' (revisar)')
            val.append(('aviso', 'resumen_mensual', f'{nombre}: {pesos(excel - calculado)} (se agregó como concepto del resultado)'))
    otros = sum(c.monto for c in obra.conceptos_resultado.filter(activo=True))
    excel_rf, web_rf = _monto(filas, 'resultado_final'), web.resultado_final(otros)
    if abs(excel_rf - web_rf) > TOL_RESUMEN:
        val.append(('aviso', 'resumen_mensual', f'el resultado final del RESUMEN ({pesos(excel_rf)}) no es la suma de sus filas; '
                                                f'la web calcula {pesos(web_rf)}'))


def _formula_que_calza(texto, valor, donde, descartadas):
    """El cálculo de una celda (sin "=", con coma decimal, como lo escribe el generador) solo si da exactamente el valor
    de la celda; si no, se descarta (el valor manda) y se anota en `descartadas`."""
    formula = _con_igual(a_texto(texto))
    if not formula:
        return ''
    try:
        ok = abs(evaluar_formula(formula) - valor) <= 1e-9 * max(1.0, abs(valor))
    except ErrorProyeccion:
        ok = False
    if not ok:
        descartadas.append(f'{donde} ({formula})')
        return ''
    return formula


def _suma_como_formula(terminos):
    """[58174850, 5000000.5] -> "58174850+5000000,5" (coma decimal, como en la web)."""
    out = ''
    for x in terminos:
        s = repr(float(x)).rstrip('0').rstrip('.') if not float(x).is_integer() else str(int(x))
        s = s.replace('.', ',')
        out += s if not out else (s if s.startswith('-') else '+' + s)
    return out


def _con_igual(formula):
    """En el archivo la fórmula va sin "=" (si no, Excel la toma como fórmula); en la web se muestra como en el Excel."""
    return ('=' + formula.lstrip('=')) if formula else ''


def _texto_monto(x):
    return str(int(round(x))) if abs(x - round(x)) < 0.005 else f'{x:.2f}'

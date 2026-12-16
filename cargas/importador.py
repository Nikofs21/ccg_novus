"""Importación del archivo de carga (formato v1, docs/formato-carga-v1.md).

Flujo: leer el .xlsx → convertir cada columna al tipo de su campo → revisar → si nada bloquea, guardar todo en una
sola transacción como borrador. La web no confía en la hoja "validaciones" del generador: revisa todo por su cuenta y
guarda esas validaciones aparte, como "del generador".

Niveles:
- bloquea: no se guarda nada; hay que corregir el archivo y volver a subirlo.
- confirmar: se guarda como borrador, pero no se puede publicar hasta que Novus confirme (faltan gastos publicados).
- aviso / info: se guarda y se muestra.
"""
import collections
import datetime as dt
from dataclasses import dataclass, field

import openpyxl
from django.conf import settings
from django.db import models, transaction

from .models import (MODELOS_DETALLE, Adicional, Ajuste, CambioGasto, Carga, CuentaCarga, EliminacionGasto, Gasto,
                     Inventario, LineaOC, LineaSC, PartidaPresupuesto, Validacion)

VERSION_FORMATO = '1.0'
HOJAS_OBLIGATORIAS = ['obra'] + [m.HOJA for m in MODELOS_DETALLE]
CAMPOS_AJUSTE = {'presupuesto', 'ganado', 'sub_x_ejecutar', 'oc_x_recibir', 'stock', 'gastado', 'gasto', 'stock_fijo', 'ganado_mes'}
# Columnas de la hoja "obra" que se guardan en Carga (las demás —codigo_obra, nombre_obra, empresa— solo se revisan)
CAMPOS_OBRA = ['version_formato', 'fecha_corte', 'mes_cerrado', 'primer_mes', 'sistema_origen', 'uf_contrato', 'contrato_uf',
               'adicionales_uf', 'otros_uf', 'uf_por_facturar', 'fecha_uf_por_facturar', 'uf_ponderada_ccg', 'reajuste_metodo',
               'uf_base_reajuste', 'reajuste_divisor', 'reajuste_factor', 'reajuste_formula', 'hoja_presupuesto', 'ganado_mensual']
REGLAS_GANADO_MENSUAL = ('', 'ep', 'produccion')
# Para comparar un gasto contra la carga publicada: todo salvo la fila (cambia si se insertan o borran filas en GASTOS)
CAMPOS_GASTO_COMPARADOS = [f.name for f in Gasto._meta.concrete_fields if f.name not in ('id', 'carga', 'fila_ccg', 'corr')]
# Monto que se informa cuando una línea tiene una cuenta que no existe en la hoja "cuentas"
MONTO_POR_HOJA = {PartidaPresupuesto: 'presupuesto', Adicional: 'monto_pesos', Gasto: 'monto', LineaOC: 'monto_por_recibir',
                  LineaSC: 'saldo_pesos', Inventario: 'stock_valorizado', Ajuste: 'monto'}
MAX_LISTA = 10


@dataclass
class Resultado:
    carga: Carga | None
    validaciones: list = field(default_factory=list)  # (nivel, hoja, detalle)

    @property
    def bloqueada(self):
        return self.carga is None

    def de_nivel(self, nivel):
        return [v for v in self.validaciones if v[0] == nivel]


# ------------------------------------------------------------------ conversión de valores
def a_texto(v):
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'sí' if v else 'no'
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, dt.datetime):
        return v.date().isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    return str(v).strip()


def a_cuenta(v):
    return a_texto(v).upper().replace(' ', '')


def a_numero(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError
    return float(v)


def a_entero(v):
    n = a_numero(v)
    if n is None:
        return None
    if not n.is_integer():
        raise ValueError
    return int(n)


def a_fecha(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        return dt.date.fromisoformat(v.strip()[:10])
    raise ValueError


def convertir(campo, v):
    if campo.name == 'cc':
        valor = a_cuenta(v)
    elif isinstance(campo, models.FloatField):
        return a_numero(v)
    elif isinstance(campo, models.DateField):
        return a_fecha(v)
    elif isinstance(campo, models.IntegerField):
        return a_entero(v)
    else:
        valor = a_texto(v)
    if getattr(campo, 'max_length', None) and len(valor) > campo.max_length:
        raise ValueError
    return valor


def texto_valor(v):
    """Valor legible para guardar en el historial de cambios."""
    if v is None or v == '':
        return ''
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(round(v, 4))
    if isinstance(v, dt.date):
        return v.isoformat()
    return str(v)


def comparable(v):
    return round(v, 2) if isinstance(v, float) else v


def lista(xs):
    xs = list(xs)
    return ', '.join(str(x) for x in xs[:MAX_LISTA]) + (f' … ({len(xs)} en total)' if len(xs) > MAX_LISTA else '')


def pesos(x):
    return f'${x:,.0f}'.replace(',', '.')


def fmt_fecha(d):
    return d.strftime('%d-%m-%Y') if d else '(sin fecha)'


def mes(d):
    return d.replace(day=1) if d else None


# ------------------------------------------------------------------ lectura
def leer_libro(archivo):
    """{hoja: (encabezados, [(n° de fila en Excel, valores), ...])}. Ignora filas completamente vacías."""
    wb = openpyxl.load_workbook(archivo, read_only=True, data_only=True)
    hojas = {}
    try:
        for ws in wb.worksheets:
            it = ws.iter_rows(values_only=True)
            enc = next(it, None)
            if enc is None:
                hojas[ws.title] = ([], [])
                continue
            enc = [a_texto(c) for c in enc]
            filas = [(n, r) for n, r in enumerate(it, start=2) if any(v not in (None, '') for v in r)]
            hojas[ws.title] = (enc, filas)
    finally:
        wb.close()
    return hojas


def leer_hoja(modelo, hojas, val):
    """Lista de dicts con los campos del modelo. Registra en val las columnas obligatorias que faltan y los valores
    que no se pueden convertir (ambos bloquean)."""
    enc, filas = hojas.get(modelo.HOJA, ([], []))
    if not filas:
        return []
    faltan = [c for c in modelo.REQUERIDAS if c not in enc]
    if faltan:
        val.append(('bloquea', modelo.HOJA, f'faltan columnas obligatorias: {", ".join(faltan)}'))
        return []
    campos = [f for f in modelo._meta.concrete_fields if f.name not in ('id', 'carga', 'orden')]
    pos = {c: i for i, c in enumerate(enc) if c}
    no_vienen = [f.name for f in campos if f.name not in pos]
    if no_vienen:
        val.append(('info', modelo.HOJA, f'columnas que no vienen (quedan vacías): {", ".join(no_vienen)}'))
    malos = collections.defaultdict(list)
    registros = []
    for n, r in filas:
        d = {}
        for f in campos:
            i = pos.get(f.name)
            v = r[i] if i is not None and i < len(r) else None
            try:
                d[f.name] = convertir(f, v)
            except ValueError:
                malos[f.name].append(n)
                d[f.name] = None
        registros.append(d)
    for col, ns in malos.items():
        f = modelo._meta.get_field(col)
        tipo = ('número' if isinstance(f, (models.FloatField, models.IntegerField)) else 'fecha' if isinstance(f, models.DateField)
                else f'texto de hasta {f.max_length} caracteres')
        val.append(('bloquea', modelo.HOJA, f'columna "{col}": se esperaba {tipo} en las filas {lista(ns)}'))
    return registros


def leer_obra(hojas, val):
    enc, filas = hojas.get('obra', ([], []))
    if not filas:
        val.append(('bloquea', 'obra', 'la hoja "obra" está vacía'))
        return None
    r = filas[0][1]
    crudo = {c: (r[i] if i < len(r) else None) for i, c in enumerate(enc) if c}
    datos = {'codigo_obra': a_texto(crudo.get('codigo_obra')), 'nombre_obra': a_texto(crudo.get('nombre_obra')),
             'empresa': a_texto(crudo.get('empresa'))}
    v = crudo.get('version_formato')
    datos['version_formato'] = f'{v:.1f}' if isinstance(v, (int, float)) and not isinstance(v, bool) else a_texto(v)
    for nombre in CAMPOS_OBRA[1:]:
        f = Carga._meta.get_field(nombre)
        try:
            datos[nombre] = convertir(f, crudo.get(nombre))
        except ValueError:
            val.append(('bloquea', 'obra', f'columna "{nombre}": valor no válido ({crudo.get(nombre)!r})'))
            datos[nombre] = None
    datos['ganado_mensual'] = (datos.get('ganado_mensual') or '').strip().lower()
    if datos['ganado_mensual'] not in REGLAS_GANADO_MENSUAL:
        val.append(('bloquea', 'obra', f'columna "ganado_mensual": "{datos["ganado_mensual"]}" no es ep ni produccion'))
    return datos


def leer_validaciones_generador(hojas):
    enc, filas = hojas.get('validaciones', ([], []))
    pos = {c: i for i, c in enumerate(enc)}
    if not {'nivel', 'detalle'} <= set(pos):
        return []
    out = []
    for _, r in filas:
        g = lambda c: a_texto(r[pos[c]]) if c in pos and pos[c] < len(r) else ''  # noqa: E731
        if g('detalle'):
            out.append((g('nivel') or 'info', g('hoja'), g('detalle')))
    return out


# ------------------------------------------------------------------ revisiones
def revisar_obra(obra, datos, publicada, val):
    if datos['version_formato'] != VERSION_FORMATO:
        val.append(('bloquea', 'obra', f'versión de formato "{datos["version_formato"]}"; la web lee la {VERSION_FORMATO}'))
    if not datos['fecha_corte']:
        val.append(('bloquea', 'obra', 'falta la fecha de corte'))
    if datos['codigo_obra'].strip().upper() != obra.codigo.strip().upper():
        val.append(('bloquea', 'obra', f'el archivo es de la obra "{datos["codigo_obra"]}" y se está subiendo a la obra {obra.codigo}'))
    if not datos['sistema_origen']:
        val.append(('aviso', 'obra', f'el archivo no dice el sistema de origen (la obra es {obra.sistema_origen})'))
    elif datos['sistema_origen'] != obra.sistema_origen:
        val.append(('aviso', 'obra', f'el archivo dice sistema de origen "{datos["sistema_origen"]}" y la obra es {obra.sistema_origen}'))
    if datos['mes_cerrado'] and datos['fecha_corte'] and mes(datos['mes_cerrado']) > mes(datos['fecha_corte']):
        val.append(('aviso', 'obra', f'el mes cerrado ({datos["mes_cerrado"]:%m-%Y}) es posterior a la fecha de corte '
                                     f'({fmt_fecha(datos["fecha_corte"])})'))
    if publicada and datos['fecha_corte'] and datos['fecha_corte'] <= publicada.fecha_corte:
        val.append(('bloquea', 'obra', f'la carga publicada es del {fmt_fecha(publicada.fecha_corte)} y este archivo trae fecha de corte '
                                       f'{fmt_fecha(datos["fecha_corte"])}. Revisa que estés usando el archivo correcto. Si hay que '
                                       f'corregir la carga publicada, primero hay que anularla.'))


def revisar_estructura(hojas, val):
    for h in HOJAS_OBLIGATORIAS:
        if h not in hojas:
            val.append(('bloquea', h, f'falta la hoja "{h}"'))


def revisar_cuentas(det, obra, val):
    cuentas = det[CuentaCarga]
    vistas = collections.Counter(d['cc'] for d in cuentas)
    rep = [cc for cc, n in vistas.items() if n > 1]
    if rep:
        val.append(('bloquea', 'cuentas', f'cuentas repetidas: {lista(rep)}'))
    if not cuentas:
        val.append(('bloquea', 'cuentas', 'la hoja "cuentas" está vacía'))
    codigos = set(vistas)
    for modelo, campo_monto in MONTO_POR_HOJA.items():
        fuera = collections.defaultdict(lambda: [0, 0.0, 0])  # líneas, monto, líneas con monto
        for d in det[modelo]:
            if d['cc'] not in codigos:
                fuera[d['cc']][0] += 1
                fuera[d['cc']][1] += d.get(campo_monto) or 0
                fuera[d['cc']][2] += bool(d.get(campo_monto))
        for cc, (n, monto, con_monto) in sorted(fuera.items()):
            # todas en $0 (ej. recepciones anuladas con cuenta "-"): no mueven montos -> info
            val.append(('aviso' if con_monto else 'info', modelo.HOJA,
                        f'{n} líneas con cuenta "{cc or "(vacía)"}" que no existe en la hoja cuentas; {campo_monto} = {pesos(monto)}'))
    dejan = list(obra.cuentas.filter(activa=True).exclude(cc__in=codigos).values_list('cc', flat=True))
    if dejan and cuentas:
        val.append(('aviso', 'cuentas', f'{len(dejan)} cuentas de la obra no vienen en esta carga: {lista(dejan)}'))
        from proyecciones.models import Proyeccion
        con_proy = Proyeccion.objects.filter(cuenta__obra=obra, cuenta__cc__in=dejan).exclude(total=0).values_list('cuenta__cc', 'total')
        if con_proy:
            val.append(('aviso', 'cuentas', f'cuentas con proyección que no vienen en esta carga (la proyección se mantiene): '
                                            f'{lista(f"{cc} {pesos(t)}" for cc, t in con_proy)}'))


def revisar_gastos(gastos, datos, val):
    sin = [i for i, d in enumerate(gastos) if not d['corr']]
    if sin:
        val.append(('bloquea', 'gastos', f'{len(sin)} líneas sin correlativo (filas de GASTOS en el CCG: '
                                         f'{lista(gastos[i]["fila_ccg"] for i in sin)})'))
    por_corr = collections.defaultdict(list)
    for d in gastos:
        if d['corr']:
            por_corr[d['corr']].append(d)
    distintos, identicos = [], []
    for corr, ds in por_corr.items():
        if len(ds) > 1:
            claves = {tuple(comparable(d[c]) for c in CAMPOS_GASTO_COMPARADOS) for d in ds}
            (distintos if len(claves) > 1 else identicos).append(f'{corr} (filas {"/".join(str(d["fila_ccg"]) for d in ds)})')
    if distintos:
        val.append(('bloquea', 'gastos', f'{len(distintos)} correlativos repetidos con líneas distintas: {lista(distintos)}. '
                                         f'Los correlativos deben ser únicos y estables.'))
    if identicos:
        val.append(('aviso', 'gastos', f'{len(identicos)} correlativos repetidos con la línea idéntica (la web las suma, igual que el CCG): '
                                       f'{lista(identicos)}'))
    ep = collections.Counter((d['documento'], d['cc']) for d in gastos if d['origen'].upper() == 'SC' and d['documento'])
    for (doc, cc), n in sorted(ep.items()):
        if n > 1:
            val.append(('aviso', 'gastos', f'estado de pago {doc} aparece {n} veces en la cuenta {cc}; la web las suma'))
    pm = mes(datos.get('primer_mes'))
    antes = [d for d in gastos if pm and d['periodo'] and mes(d['periodo']) < pm]
    if antes:
        val.append(('aviso', 'gastos', f'{len(antes)} gastos con período anterior al primer mes ({pm:%m-%Y}); '
                                       f'monto = {pesos(sum(d["monto"] or 0 for d in antes))}'))
    ceros = sum(1 for d in gastos if not d['monto'])
    if ceros:
        val.append(('info', 'gastos', f'{ceros} líneas de gasto en $0 (no afectan montos)'))
    return por_corr


def revisar_sc(lineas, val):
    claves = collections.Counter((d['nro_sc'], d['n_linea'], d['cc_iconstruye']) for d in lineas)
    rep = [f'{a}|{b}|{c}' for (a, b, c), n in claves.items() if n > 1]
    if rep:
        val.append(('bloquea', 'sc_lineas', f'{len(rep)} claves de SC repetidas (n° SC | línea | cuenta iConstruye): {lista(rep)}'))


def revisar_ajustes(ajustes, val):
    malos = sorted({d['campo'] for d in ajustes if d['campo'] not in CAMPOS_AJUSTE})
    if malos:
        val.append(('bloquea', 'ajustes', f'campos de ajuste desconocidos: {", ".join(malos)} '
                                          f'(válidos: {", ".join(sorted(CAMPOS_AJUSTE))})'))


def comparar_gastos(por_corr, publicada, val):
    """Compara los gastos contra la carga publicada, por correlativo. Devuelve (cambios, eliminados)."""
    if not publicada:
        return [], []
    anteriores = collections.defaultdict(list)
    for d in Gasto.objects.filter(carga=publicada).values('corr', 'fila_ccg', *CAMPOS_GASTO_COMPARADOS):
        anteriores[d['corr']].append(d)
    cambios, eliminados, comunes = [], [], 0
    de_contenido, solo_cuenta = [], []  # correlativos
    for corr, ants in anteriores.items():
        ant = ants[0]
        if corr not in por_corr:
            eliminados.append((corr, {k: texto_valor(v) for k, v in ant.items()}))
            continue
        comunes += 1
        nuevo = por_corr[corr][0]
        dif = [(c, ant[c], nuevo[c]) for c in CAMPOS_GASTO_COMPARADOS if comparable(ant[c]) != comparable(nuevo[c])]
        if not dif:
            continue
        es_solo_cuenta = [c for c, _, _ in dif] == ['cc']
        (solo_cuenta if es_solo_cuenta else de_contenido).append(corr)
        cambios += [(corr, c, texto_valor(a), texto_valor(b), es_solo_cuenta) for c, a, b in dif]
    ref = f'la carga publicada del {fmt_fecha(publicada.fecha_corte)}'
    pct, maximo = settings.CARGA_UMBRAL_CAMBIOS_PCT, settings.CARGA_UMBRAL_CAMBIOS_MAX
    n = len(de_contenido)  # los cambios solo de cuenta no cuentan para el umbral
    if n and (n > maximo or 100 * n / comunes > pct):
        val.append(('bloquea', 'gastos', f'cambiaron {n} de los {comunes} gastos que ya estaban en {ref} '
                                         f'({100 * n / comunes:.1f}%; el máximo es {pct:g}% o {maximo}; sin contar cambios solo de cuenta). '
                                         f'Parece una base distinta: revisa que estés usando el CCG correcto.'))
    elif n:
        val.append(('aviso', 'gastos', f'{n} gastos cambiaron respecto de {ref} (correlativos {lista(sorted(de_contenido))})'))
    if solo_cuenta:
        val.append(('aviso', 'gastos', f'{len(solo_cuenta)} gastos cambiaron solo de cuenta respecto de {ref}; quedan pendientes de revisión '
                                       f'(correlativos {lista(sorted(solo_cuenta))})'))
    if eliminados:
        val.append(('confirmar', 'gastos', f'faltan {len(eliminados)} gastos que estaban en {ref} (correlativos '
                                           f'{lista(c for c, _ in eliminados)}). Novus debe confirmar que se eliminaron a propósito '
                                           f'antes de publicar.'))
    return cambios, eliminados


# ------------------------------------------------------------------ entrada principal
def importar(archivo, obra, usuario, nombre_archivo=''):
    """Lee, revisa y, si nada bloquea, guarda la carga como borrador. archivo: ruta o archivo abierto (binario)."""
    val = []
    try:
        hojas = leer_libro(archivo)
    except Exception as e:  # archivo dañado o no es .xlsx
        return Resultado(None, [('bloquea', '', f'no se pudo leer el archivo como Excel (.xlsx): {e}')])
    revisar_estructura(hojas, val)
    datos = leer_obra(hojas, val)
    if datos is None or any(v[0] == 'bloquea' for v in val):
        return Resultado(None, val)

    publicada = obra.cargas.filter(estado=Carga.Estado.PUBLICADA).first()
    revisar_obra(obra, datos, publicada, val)
    det = {m: leer_hoja(m, hojas, val) for m in MODELOS_DETALLE}
    revisar_cuentas(det, obra, val)
    por_corr = revisar_gastos(det[Gasto], datos, val)
    revisar_sc(det[LineaSC], val)
    revisar_ajustes(det[Ajuste], val)
    cambios, eliminados = comparar_gastos(por_corr, publicada, val)
    if any(v[0] == 'bloquea' for v in val):
        return Resultado(None, val)

    generador = leer_validaciones_generador(hojas)
    with transaction.atomic():
        carga = Carga.objects.create(obra=obra, nombre_archivo=nombre_archivo[:255], comparada_con=publicada,
                                     pendiente_confirmar_eliminaciones=bool(eliminados), subida_por=usuario,
                                     **{c: datos[c] for c in CAMPOS_OBRA})
        for i, d in enumerate(det[CuentaCarga], start=1):
            d['orden'] = i
        for modelo, registros in det.items():
            modelo.objects.bulk_create([modelo(carga=carga, **d) for d in registros], batch_size=2000)
        Validacion.objects.bulk_create(
            [Validacion(carga=carga, origen='web', nivel=n, hoja=h, detalle=t) for n, h, t in val]
            + [Validacion(carga=carga, origen='generador', nivel=n if n in Validacion.Nivel.values else 'info', hoja=h[:40], detalle=t)
               for n, h, t in generador])
        CambioGasto.objects.bulk_create([CambioGasto(carga=carga, corr=c, campo=k, antes=a, despues=b, pendiente_revision=p)
                                         for c, k, a, b, p in cambios])
        EliminacionGasto.objects.bulk_create([EliminacionGasto(carga=carga, corr=c, contenido=x) for c, x in eliminados])
    return Resultado(carga, val)

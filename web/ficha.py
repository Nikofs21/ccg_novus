"""Datos de la ficha de una cuenta: hojita de proyección, partidas del presupuesto (como la tabla de la hojita del CCG),
comprometido (SC y OC), gasto por mes, cierres, historial y comentarios. Los montos salen de la carga y del cálculo
(calculo.calcular); aquí solo se agrupan para mostrarlos, y cada grupo suma lo mismo que su indicador."""
import collections
from dataclasses import dataclass, field

from calculo.motor import mes, uf_ponderada
from proyecciones.models import CambioProyeccion, Cierre, CierreCuenta, Comentario, Proyeccion
from proyecciones.servicios import DESCRIPCION_AJUSTE

SIN_PARTIDA = '(sin partida en el BASE)'


@dataclass
class Partida:
    etapa: str
    subetapa: str
    nombre: str
    unidad: str
    cantidad: float | None
    total: float = 0.0
    insumos: list = field(default_factory=list)  # [dict(descripcion, presupuesto, detalle)]


def partidas(carga, cc):
    """Partidas de la cuenta agrupadas por etapa › subetapa › partida, en el orden del BASE. Dentro de cada partida, los
    insumos con la misma descripción se suman (como la tabla dinámica de la hojita)."""
    grupos = collections.OrderedDict()
    for p in carga.partidapresupuesto_set.filter(cc=cc).order_by('fila_base', 'id'):
        # fila con etapa pero sin partida (ej. una línea agregada a mano en gastos generales): se muestra como en la
        # tabla dinámica del Excel, con la partida "en blanco"
        nombre = p.partida or (SIN_PARTIDA if (p.etapa or p.subetapa) else '')
        clave = (p.etapa, p.subetapa, nombre)
        g = grupos.get(clave)
        if g is None:
            g = grupos[clave] = Partida(etapa=p.etapa, subetapa=p.subetapa, nombre=nombre, unidad=p.unidad_partida,
                                        cantidad=p.cantidad_partida)
        g.total += p.presupuesto or 0
        ins = next((i for i in g.insumos if i['descripcion'] == p.descripcion), None)
        if ins is None:
            ins = dict(descripcion=p.descripcion or p.codigo or '(sin descripción)', presupuesto=0.0, detalle=[])
            g.insumos.append(ins)
        ins['presupuesto'] += p.presupuesto or 0
        if p.cantidad is not None and p.precio_unitario is not None:
            ins['detalle'].append((p.codigo, p.cantidad, p.unidad, p.precio_unitario))
            ins.setdefault('_pu', []).append((p.presupuesto or 0, p.precio_unitario, p.unidad or ''))
    for g in grupos.values():
        for ins in g.insumos:
            ins.update(_cantidad_y_pu(ins.pop('_pu', None)))
    return list(grupos.values())


def _cantidad_y_pu(filas):
    """Cantidad, unidad y precio unitario de un insumo (filas: [(presupuesto, pu, unidad)]). La cantidad es presupuesto ÷
    P.U. y no la del BASE: en LN la del BASE es por unidad de partida (1 m2 de OSB por m2 de tabique), en BEFCO la total; así
    cantidad × P.U. da siempre el presupuesto. Si se juntan precios distintos, el P.U. es el promedio ponderado. Sin precio,
    o con unidades distintas, quedan vacíos."""
    vacio = dict(cantidad=None, unidad='', pu=None)
    if not filas or len({u.strip().lower() for _, _, u in filas}) > 1 or any(not pu for _, pu, _ in filas):
        return vacio
    cantidad = sum(ppto / pu for ppto, pu, _ in filas)
    if not cantidad:
        return vacio
    return dict(cantidad=cantidad, unidad=filas[0][2], pu=sum(ppto for ppto, _, _ in filas) / cantidad)


def es_mano_de_obra(cc):
    """Cuentas de mano de obra (acordado 16-12-2026): en BEFCO empiezan con "O", en LN con "6". A ellas no se traspasan
    insumos del presupuesto: la mano de obra va a su subcontrato o a su cuenta."""
    return str(cc)[:1] in ('O', '6')


def insumos_para_hojita(lista):
    """Líneas para "Traspasar a la hojita": los insumos de las partidas de la cuenta, juntando el mismo insumo (descripción,
    unidad y P.U.) de distintas partidas. Cantidad × P.U. = presupuesto, así la sección suma lo mismo que las partidas.
    Insumo sin precio o con unidades distintas: 1 gl por su presupuesto."""
    out = collections.OrderedDict()
    for p in lista:
        for i in p.insumos:
            if i['pu']:
                clave = (i['descripcion'], i['unidad'], round(i['pu'], 6))
                li = out.setdefault(clave, dict(descripcion=i['descripcion'], unidad=i['unidad'], cantidad=0.0,
                                                precio_unitario=i['pu']))
                li['cantidad'] += i['cantidad']
            elif i['presupuesto']:
                clave = (i['descripcion'], 'gl', None)
                li = out.setdefault(clave, dict(descripcion=i['descripcion'], unidad='gl', cantidad=1.0, precio_unitario=0.0))
                li['precio_unitario'] += i['presupuesto']
    return list(out.values())


def arbol_partidas(lista):
    """[(etapa, [(subetapa, [Partida])])] para mostrar los títulos una sola vez."""
    out = []
    for p in lista:
        if not out or out[-1][0] != p.etapa:
            out.append((p.etapa, []))
        subs = out[-1][1]
        if not subs or subs[-1][0] != p.subetapa:
            subs.append((p.subetapa, []))
        subs[-1][1].append(p)
    return out


def adicionales(carga, cc):
    """Adicionales de la cuenta en pesos, igual que el cálculo (monto en pesos; si no, UF × UF ponderada)."""
    h4, _ = uf_ponderada({f: getattr(carga, f) for f in ('contrato_uf', 'adicionales_uf', 'otros_uf', 'uf_por_facturar')},
                         list(carga.epobra_set.values('neto_uf', 'neto_pesos')))
    out = []
    for a in carga.adicional_set.filter(cc=cc).order_by('fila', 'id'):
        if a.monto_pesos is not None:
            monto = a.monto_pesos
        elif a.monto_uf is not None and h4:
            monto = a.monto_uf * h4
        else:
            monto = 0.0
        out.append(dict(n=a.n_adicional, descripcion=a.descripcion or a.nota or a.origen, monto=monto))
    return out


def ajustes(carga, cc):
    return list(carga.ajuste_set.filter(cc=cc).values('campo', 'periodo', 'monto', 'motivo'))


def subcontratos(carga, cc):
    """SC de la cuenta: monto y saldo sumando sus líneas de esta cuenta. Σ saldo = SC por ejecutar (sin ajustes)."""
    sc = collections.OrderedDict()
    for li in carga.lineasc_set.filter(cc=cc).order_by('nro_sc', 'id'):
        s = sc.setdefault(li.nro_sc, dict(nro=li.nro_sc, subcontratista=li.subcontratista, actividad=li.actividad,
                                          estado=li.estado, monto=0.0, saldo=0.0, lineas=[]))
        s['monto'] += li.monto_pesos or 0
        s['saldo'] += li.saldo_pesos or 0
        s['lineas'].append(li)
    for s in sc.values():
        s['avance'] = (1 - s['saldo'] / s['monto']) if s['monto'] else None
        s['bajo'] = s['monto'] > 0 and 0 < s['saldo'] < 0.05 * s['monto']
    return sorted(sc.values(), key=lambda s: -abs(s['saldo']))


def ordenes(carga, cc):
    """OC de la cuenta con algo por recibir. Σ por recibir = OC por recibir (sin ajustes)."""
    oc = collections.OrderedDict()
    for li in carga.lineaoc_set.filter(cc=cc).order_by('oc', 'id'):
        o = oc.setdefault(li.oc, dict(oc=li.oc, nombre=li.nombre_oc, proveedor=li.proveedor, fecha=li.fecha, por_recibir=0.0,
                                      monto=0.0, lineas=[]))
        o['por_recibir'] += li.monto_por_recibir or 0
        o['monto'] += li.monto_oc or 0
        o['lineas'].append(li)
    con_saldo = [o for o in oc.values() if round(o['por_recibir']) != 0]
    return sorted(con_saldo, key=lambda o: -abs(o['por_recibir'])), len(oc) - len(con_saldo)


def gasto_mensual(res, cc):
    """[(mes, monto)] de la cuenta (gastos + ajustes de gasto), del más antiguo al más nuevo; los sin período al final."""
    meses = [(m, v) for (c, m), v in res.gasto_mes.items() if c == cc and round(v) != 0]
    con = sorted((m, v) for m, v in meses if m)
    sin = [(None, v) for m, v in meses if not m]
    return con + sin


def gastos_del_mes(carga, cc, periodo):
    qs = carga.gasto_set.filter(cc=cc)
    if periodo:
        qs = qs.filter(periodo__year=periodo.year, periodo__month=periodo.month)
    else:
        qs = qs.filter(periodo__isnull=True)
    gastos = list(qs.order_by('fecha_emision', 'corr'))
    ajs = [a for a in carga.ajuste_set.filter(cc=cc, campo='gasto') if mes(a.periodo) == periodo]
    return gastos, ajs


def cierres(obra, cc, actual):
    """[(periodo, proyección, diferencia con el cierre anterior)] del más nuevo al más antiguo, empezando por "actual"."""
    filas = list(CierreCuenta.objects.filter(cierre__obra=obra, cierre__estado=Cierre.Estado.VIGENTE, cc=cc)
                 .order_by('-cierre__periodo').values_list('cierre__periodo', 'proyeccion'))
    serie = [(None, actual)] + filas
    out = []
    for i, (p, v) in enumerate(serie):
        prev = serie[i + 1][1] if i + 1 < len(serie) else None
        out.append((p, v, (v - prev) if v is not None and prev is not None else None))
    return out


def hojita(cuenta):
    """(proyección o None, líneas como dicts para la pantalla, versión)."""
    p = Proyeccion.objects.filter(cuenta=cuenta).first()
    if not p:
        return None, [], 0
    lineas = [dict(seccion=li.seccion, descripcion=li.descripcion, unidad=li.unidad, cantidad=li.cantidad,
                   precio_unitario=li.precio_unitario, formula_cantidad=li.formula_cantidad, formula_precio=li.formula_precio,
                   total=li.total, origen=li.origen)
              for li in p.lineas.all()]
    return p, lineas, p.version


def secciones(lineas):
    """[(sección, [líneas], subtotal)] en el orden de las líneas."""
    out = []
    for li in lineas:
        if not out or out[-1][0] != li['seccion']:
            out.append((li['seccion'], [], 0.0))
        s, ls, t = out[-1]
        ls.append(li)
        out[-1] = (s, ls, t + li['total'])
    return out


def historial(proyeccion):
    if not proyeccion:
        return []
    return list(CambioProyeccion.objects.filter(proyeccion=proyeccion).select_related('usuario'))


def comentarios(cuenta):
    return list(Comentario.objects.filter(cuenta=cuenta, borrado=False).select_related('autor').order_by('-creado_en'))


__all__ = ['DESCRIPCION_AJUSTE', 'adicionales', 'ajustes', 'arbol_partidas', 'cierres', 'comentarios', 'gasto_mensual',
           'gastos_del_mes', 'hojita', 'historial', 'ordenes', 'partidas', 'secciones', 'subcontratos']

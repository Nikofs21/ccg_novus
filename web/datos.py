"""Arma lo que muestran las pantallas de una obra: indicadores, alertas, familias, gráficos. Todo sale del cálculo
(calculo.calcular) con las proyecciones vigentes y los conceptos del resultado; aquí no se calcula nada nuevo."""
import collections
import datetime as dt
from dataclasses import dataclass, field

from calculo import CAMPOS, calcular, motor
from cargas.models import Carga
from proyecciones.models import Cierre
from proyecciones.servicios import conceptos_vigentes, vigentes

SALDO_BAJO_SC = 0.05  # subcontratos con saldo bajo el 5 % del contrato
TOP_CAMBIOS = 5


def carga_visible(obra, usuario, carga_id=None):
    """La carga publicada; Novus puede pedir ver un borrador."""
    publicada = obra.cargas.filter(estado=Carga.Estado.PUBLICADA).first()
    if carga_id and usuario.es_novus:
        pedida = obra.cargas.filter(pk=carga_id, estado__in=[Carga.Estado.BORRADOR, Carga.Estado.PUBLICADA]).first()
        if pedida:
            return pedida
    return publicada


def borradores(obra):
    return list(obra.cargas.filter(estado=Carga.Estado.BORRADOR).order_by('-fecha_corte'))


@dataclass
class Fila:
    cc: str
    nombre: str
    familia: str
    valores: dict
    delta: float | None = None          # proyección − proyección del último cierre
    alertas: set = field(default_factory=set)
    utilidad: bool = False
    factores: dict = field(default_factory=dict)


@dataclass
class Foto:
    obra: object
    carga: object
    res: object
    filas: list
    conceptos: list
    otros: float
    resultado_final: float
    ultimo_cierre: object
    familias: list
    total: dict

    @property
    def tiene_resultado_final(self):
        """Obras con imprevistos u otros conceptos (LN): el resultado final se muestra aparte del resultado."""
        return bool(self.res.imprevistos or self.conceptos)

    @property
    def delta_resultado(self):
        """Resultado (venta − proyección) menos el del último cierre: "cómo estamos respecto del mes anterior"
        (celda BN1 del CCG de BEFCO)."""
        r = self.ultimo_cierre.resultado if self.ultimo_cierre else None
        return None if r is None else self.res.resultado_obra - r

    @property
    def delta_resultado_final(self):
        r = self.ultimo_cierre.resultado_final if self.ultimo_cierre else None
        return None if r is None else self.resultado_final - r

    @property
    def es_borrador(self):
        return self.carga.estado == Carga.Estado.BORRADOR

    def alertas(self, tipo):
        return [f for f in self.filas if tipo in f.alertas]


def factores(v):
    """Factores de una cuenta, familia o total (columnas "CF Proy", "CF Mes" y la que divide ambas en la hoja CCG; en
    familias y total, con las sumas):
      CF (factor de costo)       = proyección / (presupuesto + adicionales), sin reajuste
      FR (factor de rendimiento) = gastado / ganado
      FD (factor de desviación)  = FR / CF
    Sin denominador quedan en None (el Excel muestra 0). 'rojo': FD mayor que 1; FR mayor que el CF."""
    def div(a, b):
        return a / b if b else None
    cf = div(v['proyeccion'], v['presupuesto'] + v['adicionales'])
    fr = div(v['gastado'], v['ganado'])
    fd = div(fr, cf) if fr is not None and cf else None
    rojo = set()
    if fd is not None and fd > 1:
        rojo.add('fd')
    if fr is not None and cf is not None and fr > cf:
        rojo.add('fr')
    return dict(cf=cf, fr=fr, fd=fd, rojo=rojo)


def foto(obra, carga):
    proy = vigentes(obra)
    res = calcular(carga, proy)
    conceptos = conceptos_vigentes(obra)
    otros = sum(c['monto'] for c in conceptos)
    ultimo = obra.cierres.filter(estado=Cierre.Estado.VIGENTE).order_by('-periodo').first()
    proy_cierre = dict(ultimo.cuentas.values_list('cc', 'proyeccion')) if ultimo else {}

    sc = collections.defaultdict(lambda: [0.0, 0.0])  # cc -> [monto contratos, saldo]
    for cc, monto, saldo in carga.lineasc_set.values_list('cc', 'monto_pesos', 'saldo_pesos'):
        sc[cc][0] += monto or 0
        sc[cc][1] += saldo or 0

    filas = []
    for cc, nombre, familia in res.orden:
        v = {c: res.valor(cc, c) for c in CAMPOS}
        f = Fila(cc=cc, nombre=nombre, familia=familia or 'Sin familia', valores=v, utilidad=cc in res.utilidad,
                 factores=factores(v))
        if cc in proy_cierre and proy_cierre[cc] is not None:
            f.delta = v['proyeccion'] - proy_cierre[cc]
        if not f.utilidad:
            if round(v['dinero_para_comprar']) < 0:
                f.alertas.add('neg')
            monto, saldo = sc.get(cc, (0, 0))
            if monto > 0 and 0 < saldo < SALDO_BAJO_SC * monto:
                f.alertas.add('low')
            if f.delta is not None and round(f.delta / 1e6, 1) != 0:
                f.alertas.add('chg')
        filas.append(f)

    fams = collections.OrderedDict()
    for f in filas:
        if f.utilidad:
            continue
        t = fams.setdefault(f.familia, dict(nombre=f.familia, neg=0, delta=0.0, hay_delta=False, **dict.fromkeys(CAMPOS, 0.0)))
        for c in CAMPOS:
            t[c] += f.valores[c]
        t['neg'] += 'neg' in f.alertas
        if f.delta is not None:
            t['delta'] += f.delta
            t['hay_delta'] = True
    total = dict(**{c: sum(t[c] for t in fams.values()) for c in CAMPOS}, delta=sum(t['delta'] for t in fams.values()),
                 hay_delta=any(t['hay_delta'] for t in fams.values()), neg=sum(t['neg'] for t in fams.values()))
    for t in list(fams.values()) + [total]:
        t['venta'] = t['presupuesto'] + t['reajuste'] + t['adicionales']
        t['factores'] = factores(t)
    return Foto(obra=obra, carga=carga, res=res, filas=filas, conceptos=conceptos, otros=otros,
                resultado_final=res.resultado_final(otros), ultimo_cierre=ultimo, familias=list(fams.values()), total=total)


def cambios_desde_cierre(f):
    """Las cuentas cuya proyección más cambió desde el último cierre (información, no alerta)."""
    con = [x for x in f.filas if x.delta is not None and round(x.delta / 1e6, 1) != 0]
    return sorted(con, key=lambda x: -abs(x.delta))[:TOP_CAMBIOS], len(con), sum(x.delta for x in con)


def ganado_gastado_mensual(carga, res):
    """[(mes, ganado del mes, gastado del mes)] hasta el mes cerrado, con la regla de ganado del CCG de la obra
    (calculo.motor.ganado_gastado_mensual)."""
    return motor.mensual(carga, res)


@dataclass
class MesGanGas:
    mes: object
    ganado: float
    gastado: float
    acumulado: float                    # GAN − GAS acumulado, con los gastos anteriores al primer avance
    utilidad_obra: float | None = None  # venta − proyección presentada en el cierre de ese mes
    utilidad_empresa: float | None = None  # obras en UF: lo que cobra la empresa − proyección, en ese cierre

    @property
    def gan_gas(self):
        return self.ganado - self.gastado


def serie_gangas(obra, f, meses):
    """Serie del gráfico GAN-GAS por mes (acordado 16-12-2026): parte en el primer mes con avance (ganado); los gastos de
    los meses anteriores no se muestran como mes pero entran al gastado acumulado. Si ningún mes tiene ganado, se muestran
    todos. Las utilidades son las que se presentaron en el cierre de cada mes (congeladas); el mes cerrado de la carga,
    si aún no se cierra en la web, va con los valores de hoy. Devuelve (serie, gastos anteriores al primer mes)."""
    primero = next((k for k, (_, g, _) in enumerate(meses) if round(g)), 0)
    previo = sum(s for _, _, s in meses[:primero])
    cierres = {c.periodo: c for c in obra.cierres.filter(estado=Cierre.Estado.VIGENTE)}
    meses = [(dt.date(m.year, m.month, 1), g, s) for m, g, s in meses]
    mc = f.res.mes_cerrado
    actual = dt.date(mc.year, mc.month, 1) if mc else None
    serie, acc = [], -previo
    for m, g, s in meses[primero:]:
        acc += g - s
        c = cierres.get(m)
        if c:
            uo, ue = c.resultado, c.utilidad_empresa
        elif m == actual:
            uo, ue = f.res.resultado_obra, f.res.utilidad_empresa
        else:
            uo = ue = None
        serie.append(MesGanGas(mes=m, ganado=g, gastado=s, acumulado=acc, utilidad_obra=uo, utilidad_empresa=ue))
    return serie, previo


def resultado_por_cierre(obra, f, maximo=13):
    """[(etiqueta, resultado final)] de los últimos cierres con resultado guardado, más el actual."""
    cierres = list(obra.cierres.filter(estado=Cierre.Estado.VIGENTE, resultado_final__isnull=False).order_by('-periodo')[:maximo - 1])
    serie = [(c.periodo.strftime('%m-%Y'), c.resultado_final) for c in reversed(cierres)]
    return serie + [('actual', f.resultado_final)]

"""Motor de cálculo. `calcular_datos` es la lógica pura, traslado casi literal del calculo.py validado contra los CCG
(misma estructura para poder compararlos); `calcular` la alimenta desde una Carga de la base de datos.

Indicadores por cuenta (docs/formato-carga-v1.md → Cálculos):
- ejecutado = Σ gastos (+ ajustes de gasto)
- comprometido = ejecutado + Σ saldo SC + Σ por recibir OC
- stock = Σ inventario, o stock_fijo si existe
- gastado = Σ gastos con período ≤ mes cerrado − stock
- ganado = Σ ganado de presupuesto + adicionales (+ ajustes)
- reajuste según método (proporcional / uf_partida con la UF ponderada; factor en LN)
- dinero para comprar = proyección − comprometido
- resultado = presupuesto + reajuste + adicionales − proyección (0 en la cuenta "Utilidad", como en el CCG)
"""
import collections
import datetime as dt
from dataclasses import dataclass, field

CAMPOS_BASE = ['presupuesto', 'reajuste', 'adicionales', 'ganado', 'stock', 'sub_x_ejecutar', 'oc_x_recibir']
CAMPOS = ['presupuesto', 'reajuste', 'adicionales', 'ejecutado', 'sub_x_ejecutar', 'oc_x_recibir', 'comprometido', 'stock',
          'gastado', 'ganado', 'proyeccion', 'dinero_para_comprar', 'resultado']


def es_utilidad(nombre):
    """Cuenta "Utilidad" (7000 en LN): marcador de la utilidad del presupuesto, no es cuenta de costo. Su resultado es 0,
    igual que en el CCG; la utilidad se muestra aparte."""
    return str(nombre or '').strip().lower() == 'utilidad'


def es_imprevistos(nombre):
    """Cuenta "Imprevistos" (4092 en LN): reserva. Lo que no se ha usado suma al resultado final de la obra."""
    return str(nombre or '').strip().lower() == 'imprevistos'


def mes(d):
    """Primer día del mes (acepta date o datetime)."""
    return dt.date(d.year, d.month, 1) if d else None


def uf_ponderada(obra, ep_obra):
    """FACT!H4 = (pesos facturados REAL + UF por facturar × UF vigente) / UF total del contrato."""
    uf_total = (obra.get('contrato_uf') or 0) + (obra.get('adicionales_uf') or 0) + (obra.get('otros_uf') or 0)
    fact_uf = sum(d.get('neto_uf') or 0 for d in ep_obra)
    fact_pesos = sum(d.get('neto_pesos') or 0 for d in ep_obra)
    if not uf_total:
        return None, uf_total
    return (fact_pesos + (uf_total - fact_uf) * (obra.get('uf_por_facturar') or 0)) / uf_total, uf_total


def calcular_datos(carga, proyecciones=None, con_ajustes=True):
    """carga: dict con las hojas del archivo de carga como listas de dicts (obra, cuentas, presupuesto, adicionales,
    gastos, oc_lineas, sc_lineas, inventario, ep_obra, ajustes). proyecciones: {cc: monto vigente}.
    Devuelve (indicadores por cuenta, gasto por (cc, mes), info de la obra)."""
    obra = carga['obra'][0]
    mes_cerrado = mes(obra.get('mes_cerrado'))
    h4, uf_total = uf_ponderada(obra, carga.get('ep_obra', []))
    S = collections.defaultdict(lambda: collections.defaultdict(float))
    gasto_mes = collections.defaultdict(float)  # (cc, periodo) -> monto

    for d in carga.get('gastos', []):
        m = d.get('monto') or 0
        S[d['cc']]['ejecutado'] += m
        p = mes(d.get('periodo'))
        gasto_mes[(d['cc'], p)] += m
        if p and mes_cerrado and p <= mes_cerrado:
            S[d['cc']]['gastos_hasta_cierre'] += m
    for d in carga.get('sc_lineas', []):
        S[d['cc']]['sub_x_ejecutar'] += d.get('saldo_pesos') or 0
    for d in carga.get('oc_lineas', []):
        S[d['cc']]['oc_x_recibir'] += d.get('monto_por_recibir') or 0
    for d in carga.get('inventario', []):
        S[d['cc']]['stock'] += d.get('stock_valorizado') or 0
    metodo = obra.get('reajuste_metodo')
    for d in carga.get('presupuesto', []):
        S[d['cc']]['presupuesto'] += d.get('presupuesto') or 0
        S[d['cc']]['presupuesto_uf'] += d.get('presupuesto_uf') or 0
        S[d['cc']]['ganado'] += d.get('ganado') or 0
    for d in carga.get('adicionales', []):
        if d.get('monto_pesos') is not None:
            S[d['cc']]['adicionales'] += d['monto_pesos']
        elif d.get('monto_uf') is not None and h4:
            S[d['cc']]['adicionales'] += d['monto_uf'] * h4
        S[d['cc']]['ganado'] += d.get('ganado') or 0

    stock_fijo = {}
    if con_ajustes:
        for a in carga.get('ajustes', []):
            campo, cc, monto = a['campo'], a['cc'], a.get('monto') or 0
            if campo == 'gasto':
                S[cc]['ejecutado'] += monto
                p = mes(a.get('periodo'))
                gasto_mes[(cc, p)] += monto
                if p and mes_cerrado and p <= mes_cerrado:
                    S[cc]['gastos_hasta_cierre'] += monto
            elif campo == 'presupuesto':
                S[cc]['presupuesto'] += monto
                if metodo == 'proporcional' and obra.get('reajuste_divisor'):
                    S[cc]['presupuesto_uf'] += monto / obra['reajuste_divisor']
            elif campo == 'stock_fijo':
                # stock escrito a mano en el CCG (ej. 0 en fierro tras obra gruesa): manda sobre INV mientras exista
                stock_fijo[cc] = monto
            else:
                S[cc]['ajuste_' + campo] += monto

    utilidad = {d['cc'] for d in carga.get('cuentas', []) if es_utilidad(d.get('nombre'))}
    base = obra.get('uf_base_reajuste')
    for cc in (proyecciones or {}):
        S[cc]  # cuentas con proyección y sin ningún otro dato
    for cc, v in S.items():
        if metodo == 'factor':
            v['reajuste'] = v['presupuesto'] * (obra.get('reajuste_factor') or 0)
        elif metodo in ('proporcional', 'uf_partida') and h4 is not None and base:
            v['reajuste'] = v['presupuesto_uf'] * (h4 - base)
        else:
            v['reajuste'] = 0
        for c in CAMPOS_BASE + ['gastado']:
            v[c] += v.get('ajuste_' + c, 0)
        if cc in stock_fijo:
            v['stock'] = stock_fijo[cc]
        v['proyeccion'] = (proyecciones or {}).get(cc, 0)
        v['comprometido'] = v['ejecutado'] + v['sub_x_ejecutar'] + v['oc_x_recibir']
        v['gastado'] += v['gastos_hasta_cierre'] - v['stock']
        v['dinero_para_comprar'] = v['proyeccion'] - v['comprometido']
        v['resultado'] = 0 if cc in utilidad else v['presupuesto'] + v['reajuste'] + v['adicionales'] - v['proyeccion']
    return S, gasto_mes, dict(uf_ponderada=h4, uf_total=uf_total, mes_cerrado=mes_cerrado, utilidad=utilidad)


# ------------------------------------------------------------------ desde la base de datos
@dataclass
class ResultadoCalculo:
    cuentas: dict                      # cc -> {campo: valor} (los 13 de CAMPOS)
    gasto_mes: dict                    # (cc, mes) -> monto
    orden: list                        # [(cc, nombre, familia)] en el orden del CCG
    uf_ponderada: float | None = None
    uf_total: float = 0
    mes_cerrado: dt.date | None = None
    utilidad: set = field(default_factory=set)  # cuentas de utilidad (resultado 0, se muestran aparte)
    imprevistos: set = field(default_factory=set)  # cuentas de imprevistos (reserva)

    def valor(self, cc, campo):
        return self.cuentas.get(cc, {}).get(campo, 0)

    def total(self, campo, ccs=None):
        return sum(self.valor(cc, campo) for cc in (self.cuentas if ccs is None else ccs))

    def por_familia(self):
        """{familia: {campo: total}} en el orden del CCG, sin las cuentas de utilidad."""
        out = {}
        for cc, _, familia in self.orden:
            if cc in self.utilidad:
                continue
            t = out.setdefault(familia, dict.fromkeys(CAMPOS, 0.0))
            for c in CAMPOS:
                t[c] += self.valor(cc, c)
        return out

    @property
    def utilidad_presupuesto(self):
        return self.total('presupuesto', self.utilidad)

    # ---- resultado de la obra (hoja RESUMEN de LN; en BEFCO = suma de los resultados de las cuentas)
    @property
    def venta(self):
        """Presupuesto + reajuste + adicionales de todas las cuentas, incluida la utilidad."""
        return self.total('presupuesto') + self.total('reajuste') + self.total('adicionales')

    @property
    def proyeccion_total(self):
        return self.total('proyeccion')

    @property
    def resultado_obra(self):
        """Venta − proyección (fila "Resultado" del RESUMEN)."""
        return self.venta - self.proyeccion_total

    @property
    def imprevistos_disponibles(self):
        """Lo que queda de imprevistos: su proyección menos lo ya comprometido en la cuenta. Cubre las dos formas de
        usarlos (traspasar proyección a otra cuenta, o cargar gastos/OC/SC directo a la cuenta de imprevistos)."""
        return self.total('proyeccion', self.imprevistos) - self.total('comprometido', self.imprevistos)

    def resultado_final(self, otros_conceptos=0):
        """Resultado + imprevistos disponibles + otros conceptos de la obra (reajuste de contrato, estimaciones, etc.)."""
        return self.resultado_obra + self.imprevistos_disponibles + otros_conceptos


def datos_de_carga(carga):
    """La carga de la base de datos en la misma forma que el archivo (dict de listas de dicts)."""
    obra = {f: getattr(carga, f) for f in ('mes_cerrado', 'contrato_uf', 'adicionales_uf', 'otros_uf', 'uf_por_facturar',
                                           'reajuste_metodo', 'uf_base_reajuste', 'reajuste_divisor', 'reajuste_factor')}
    return dict(
        obra=[obra],
        cuentas=list(carga.cuentacarga_set.order_by('orden').values('cc', 'nombre', 'familia')),
        presupuesto=list(carga.partidapresupuesto_set.values('cc', 'presupuesto', 'presupuesto_uf', 'ganado')),
        adicionales=list(carga.adicional_set.values('cc', 'monto_pesos', 'monto_uf', 'ganado')),
        gastos=list(carga.gasto_set.values('cc', 'monto', 'periodo')),
        oc_lineas=list(carga.lineaoc_set.values('cc', 'monto_por_recibir')),
        sc_lineas=list(carga.lineasc_set.values('cc', 'saldo_pesos')),
        inventario=list(carga.inventario_set.values('cc', 'stock_valorizado')),
        ep_obra=list(carga.epobra_set.values('neto_uf', 'neto_pesos')),
        ajustes=list(carga.ajuste_set.values('cc', 'campo', 'periodo', 'monto')),
    )


def calcular(carga, proyecciones=None):
    """Indicadores de una Carga con las proyecciones vigentes ({cc: monto})."""
    datos = datos_de_carga(carga)
    S, gasto_mes, info = calcular_datos(datos, proyecciones)
    return ResultadoCalculo(
        cuentas={cc: {c: v.get(c, 0.0) for c in CAMPOS} for cc, v in S.items()},
        gasto_mes=dict(gasto_mes),
        orden=[(d['cc'], d['nombre'], d['familia']) for d in datos['cuentas']],
        uf_ponderada=info['uf_ponderada'], uf_total=info['uf_total'], mes_cerrado=info['mes_cerrado'],
        utilidad=info['utilidad'],
        imprevistos={d['cc'] for d in datos['cuentas'] if es_imprevistos(d['nombre'])})

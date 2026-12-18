"""Gráficos SVG simples hechos en el servidor (sin librerías): se ven igual en cualquier navegador y no cargan nada externo."""
import json

from django.utils.html import escape
from django.utils.safestring import mark_safe

from .templatetags.ccg import mm

MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']


def etiqueta_mes(d):
    return f'{MESES[d.month - 1]} {d.strftime("%y")}'


def _escala(lo, hi, pasos=4):
    """Límites redondos para el eje (en pesos)."""
    if hi == lo:
        hi = lo + 1
    bruto = (hi - lo) / pasos
    mag = 10 ** (len(str(int(abs(bruto)))) - 1) if bruto >= 1 else 1
    paso = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= bruto)
    import math
    return math.floor(lo / paso) * paso, math.ceil(hi / paso) * paso, paso


def con_tarjeta(svg, puntos):
    """Envuelve un gráfico para que muestre la tarjeta del mes al pasar el mouse (static/js/graficos.js), como los gráficos
    del informe de obra de Hugin. puntos: [dict(x=posición 0–1 en el ancho, titulo=..., filas=[(etiqueta, valor, clase)])].
    Sirve para cualquier gráfico: solo hay que decir dónde está cada punto y qué mostrar."""
    datos = json.dumps(puntos, ensure_ascii=False)
    return mark_safe(f'<div class="g-hover" data-puntos="{escape(datos)}">{svg}</div>')


def _filas_tarjeta(p, empresa):
    """Lo que muestra la tarjeta de un mes del gráfico GAN-GAS (MM$)."""
    clase = lambda v: 'neg' if v is not None and round(v / 1e6, 1) < 0 else ''  # noqa: E731
    filas = [('Ganado', mm(p.ganado), ''), ('Gastado', mm(p.gastado), ''),
             ('GAN − GAS del mes', mm(p.gan_gas), clase(p.gan_gas)),
             ('GAN − GAS acumulado', mm(p.acumulado), clase(p.acumulado)),
             ('Utilidad de obra', mm(p.utilidad_obra), clase(p.utilidad_obra))]
    if empresa:
        filas.append((f'Utilidad {empresa}', mm(p.utilidad_empresa), clase(p.utilidad_empresa)))
    return filas


def _eje_y(lo0, hi0, paso, y, L, W, R):
    out, v = [], lo0
    while v <= hi0 + 1:
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="g-grid"/>'
                   f'<text x="{L - 6}" y="{y(v) + 4:.1f}" text-anchor="end" class="g-eje">{mm(v, 0)}</text>')
        v += paso
    return out


def barras_ganado_gastado(serie, empresa=None, W=760, H=240):
    """serie: [datos.MesGanGas]. Barras dobles por mes (ganado y gastado del mes) y tarjeta del mes al pasar el mouse.
    empresa: nombre para la fila "Utilidad <empresa>" (solo obras en UF)."""
    if not serie:
        return ''
    L, R, T, B = 52, 10, 10, 28
    hi = max(max(p.ganado, p.gastado) for p in serie) or 1
    lo0, hi0, paso = _escala(min(0, min(min(p.ganado, p.gastado) for p in serie)), hi)
    y = lambda v: T + (H - T - B) * (1 - (v - lo0) / (hi0 - lo0))  # noqa: E731
    bw = (W - L - R) / len(serie)
    out = _eje_y(lo0, hi0, paso, y, L, W, R)
    salto = max(1, len(serie) // 12)
    puntos = []
    for k, p in enumerate(serie):
        x = L + k * bw
        w = max(2, bw * 0.34)
        for j, (val, cls) in enumerate(((p.ganado, 'g-ganado'), (p.gastado, 'g-gastado'))):
            top, base = (y(val), y(0)) if val >= 0 else (y(0), y(val))
            out.append(f'<rect x="{x + bw * 0.14 + j * (w + 1):.1f}" y="{top:.1f}" width="{w:.1f}" height="{max(0.5, base - top):.1f}" '
                       f'class="{cls}" rx="1.5"/>')
        if k % salto == 0:
            out.append(f'<text x="{x + bw / 2:.1f}" y="{H - 10}" text-anchor="middle" class="g-eje">{escape(etiqueta_mes(p.mes))}</text>')
        puntos.append(dict(x=(x + bw / 2) / W, titulo=etiqueta_mes(p.mes), filas=_filas_tarjeta(p, empresa)))
    svg = f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="GAN-GAS por mes: ganado y gastado de cada mes">{"".join(out)}</svg>'
    return con_tarjeta(svg, puntos)


def linea_acumulada(serie, empresa=None, W=760, H=240):
    """GAN − GAS acumulado por mes (incluye los gastos anteriores al primer avance), con la tarjeta del mes."""
    if not serie:
        return ''
    L, R, T, B = 52, 10, 10, 28
    vals = [p.acumulado for p in serie]
    lo0, hi0, paso = _escala(min(0, min(vals)), max(0, max(vals)))
    y = lambda v: T + (H - T - B) * (1 - (v - lo0) / (hi0 - lo0))  # noqa: E731
    bw = (W - L - R) / len(serie)
    out = _eje_y(lo0, hi0, paso, y, L, W, R)
    P = [(L + k * bw + bw / 2, y(v)) for k, v in enumerate(vals)]
    out.append(f'<polygon points="{P[0][0]:.1f},{y(0):.1f} {" ".join(f"{a:.1f},{b:.1f}" for a, b in P)} {P[-1][0]:.1f},{y(0):.1f}" class="g-area"/>')
    out.append(f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in P)}" class="g-linea"/>')
    salto = max(1, len(serie) // 12)
    puntos = []
    for k, (p, (a, b)) in enumerate(zip(serie, P)):
        out.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="{4 if k == len(P) - 1 else 2}" class="g-punto"/>')
        if k % salto == 0:
            out.append(f'<text x="{a:.1f}" y="{H - 10}" text-anchor="middle" class="g-eje">{escape(etiqueta_mes(p.mes))}</text>')
        puntos.append(dict(x=a / W, titulo=etiqueta_mes(p.mes), filas=_filas_tarjeta(p, empresa)))
    svg = f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="GAN-GAS acumulado por mes">{"".join(out)}</svg>'
    return con_tarjeta(svg, puntos)


def seguimiento_utilidades(serie, empresa=None, W=760, H=240):
    """"Seguimiento utilidades y GAN-GAS" (como en la hoja Gráficos del CCG): una línea por indicador, un punto por cierre
    (más el mes en curso con los valores de hoy) para ver la tendencia. serie: [datos.MesGanGas]; solo los meses con
    utilidad de obra (los que tienen cierre). empresa: nombre para la línea "Utilidad <empresa>" o None (sin esa línea)."""
    pts = [p for p in serie if p.utilidad_obra is not None]
    if not pts:
        return ''
    lineas = [('Utilidad de obra', 'g-l-obra', lambda p: p.utilidad_obra)]
    if empresa:
        lineas.append((f'Utilidad {empresa}', 'g-l-empresa', lambda p: p.utilidad_empresa))
    lineas.append(('GAN − GAS acumulado', 'g-l-gangas', lambda p: p.acumulado))
    vals = [f(p) for _, _, f in lineas for p in pts if f(p) is not None]
    L, R, T, B = 52, 14, 10, 28
    lo0, hi0, paso = _escala(min(0, min(vals)), max(0, max(vals)))
    y = lambda v: T + (H - T - B) * (1 - (v - lo0) / (hi0 - lo0))  # noqa: E731
    bw = (W - L - R) / len(pts)
    xs = [L + k * bw + bw / 2 for k in range(len(pts))]
    out = _eje_y(lo0, hi0, paso, y, L, W, R)
    out.append(f'<line x1="{L}" x2="{W - R}" y1="{y(0):.1f}" y2="{y(0):.1f}" class="g-cero"/>')
    for _, cls, f in lineas:
        tramo = []  # una línea se corta en los meses sin dato (p. ej. utilidad de la empresa sin cargar)
        for x, p in zip(xs, pts):
            v = f(p)
            if v is None:
                if len(tramo) > 1:
                    out.append(f'<polyline points="{" ".join(tramo)}" class="g-l {cls}"/>')
                tramo = []
                continue
            tramo.append(f'{x:.1f},{y(v):.1f}')
            out.append(f'<circle cx="{x:.1f}" cy="{y(v):.1f}" r="3" class="g-p {cls}"/>')
        if len(tramo) > 1:
            out.append(f'<polyline points="{" ".join(tramo)}" class="g-l {cls}"/>')
    salto = max(1, len(pts) // 12)
    clase = lambda v: 'neg' if v is not None and round(v / 1e6, 1) < 0 else ''  # noqa: E731
    puntos = []
    for k, (x, p) in enumerate(zip(xs, pts)):
        if k % salto == 0:
            out.append(f'<text x="{x:.1f}" y="{H - 10}" text-anchor="middle" class="g-eje">{escape(etiqueta_mes(p.mes))}</text>')
        puntos.append(dict(x=x / W, titulo=etiqueta_mes(p.mes),
                           filas=[(t, mm(f(p)), clase(f(p))) for t, _, f in lineas]))
    svg = f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Seguimiento de utilidades y GAN-GAS por cierre">{"".join(out)}</svg>'
    return con_tarjeta(svg, puntos)


def barras_resultado(serie, W=320, H=90):
    """Resultado final por cierre (barritas; la última es la actual)."""
    if not serie:
        return ''
    vals = [v for _, v in serie]
    hi, lo = max(0, max(vals)), min(0, min(vals))
    rango = (hi - lo) or 1
    bw = W / len(serie)
    cero = H * hi / rango
    out = [f'<line x1="0" x2="{W}" y1="{cero:.1f}" y2="{cero:.1f}" class="g-grid"/>']
    for k, (et, v) in enumerate(serie):
        h = abs(v) / rango * H
        top = cero - h if v >= 0 else cero
        cls = 'g-actual' if k == len(serie) - 1 else ('g-neg' if v < 0 else 'g-hist')
        out.append(f'<rect x="{k * bw + 1.5:.1f}" y="{top:.1f}" width="{max(2, bw - 3):.1f}" height="{max(1, h):.1f}" class="{cls}" rx="2">'
                   f'<title>{escape(et)} · {mm(v)} MM$</title></rect>')
    return mark_safe(f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Resultado final por cierre" preserveAspectRatio="none">{"".join(out)}</svg>')

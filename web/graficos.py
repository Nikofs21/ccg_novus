"""Gráficos SVG simples hechos en el servidor (sin librerías): se ven igual en cualquier navegador y no cargan nada externo."""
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


def barras_ganado_gastado(meses, W=760, H=240):
    """meses: [(fecha, ganado, gastado)]. Barras dobles por mes."""
    if not meses:
        return ''
    L, R, T, B = 52, 10, 10, 28
    hi = max(max(g, s) for _, g, s in meses) or 1
    lo0, hi0, paso = _escala(min(0, min(min(g, s) for _, g, s in meses)), hi)
    y = lambda v: T + (H - T - B) * (1 - (v - lo0) / (hi0 - lo0))  # noqa: E731
    bw = (W - L - R) / len(meses)
    out = []
    v = lo0
    while v <= hi0 + 1:
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="g-grid"/>'
                   f'<text x="{L - 6}" y="{y(v) + 4:.1f}" text-anchor="end" class="g-eje">{mm(v, 0)}</text>')
        v += paso
    salto = max(1, len(meses) // 12)
    for k, (m, g, s) in enumerate(meses):
        x = L + k * bw
        w = max(2, bw * 0.34)
        for j, (val, cls, nombre) in enumerate(((g, 'g-ganado', 'ganado'), (s, 'g-gastado', 'gastado'))):
            top, base = (y(val), y(0)) if val >= 0 else (y(0), y(val))
            out.append(f'<rect x="{x + bw * 0.14 + j * (w + 1):.1f}" y="{top:.1f}" width="{w:.1f}" height="{max(0.5, base - top):.1f}" '
                       f'class="{cls}" rx="1.5"><title>{escape(etiqueta_mes(m))} · {nombre} {mm(val)} MM$</title></rect>')
        if k % salto == 0:
            out.append(f'<text x="{x + bw / 2:.1f}" y="{H - 10}" text-anchor="middle" class="g-eje">{escape(etiqueta_mes(m))}</text>')
    return mark_safe(f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Ganado y gastado por mes">{"".join(out)}</svg>')


def linea_acumulada(meses, W=760, H=240):
    """GAN − GAS acumulado por mes."""
    if not meses:
        return ''
    L, R, T, B = 52, 10, 10, 28
    pts, acc = [], 0.0
    for m, g, s in meses:
        acc += g - s
        pts.append((m, acc))
    lo0, hi0, paso = _escala(min(0, min(p for _, p in pts)), max(0, max(p for _, p in pts)))
    y = lambda v: T + (H - T - B) * (1 - (v - lo0) / (hi0 - lo0))  # noqa: E731
    bw = (W - L - R) / len(pts)
    out = []
    v = lo0
    while v <= hi0 + 1:
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="g-grid"/>'
                   f'<text x="{L - 6}" y="{y(v) + 4:.1f}" text-anchor="end" class="g-eje">{mm(v, 0)}</text>')
        v += paso
    P = [(L + k * bw + bw / 2, y(p)) for k, (_, p) in enumerate(pts)]
    out.append(f'<polygon points="{P[0][0]:.1f},{y(0):.1f} {" ".join(f"{a:.1f},{b:.1f}" for a, b in P)} {P[-1][0]:.1f},{y(0):.1f}" class="g-area"/>')
    out.append(f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in P)}" class="g-linea"/>')
    salto = max(1, len(pts) // 12)
    for k, ((m, p), (a, b)) in enumerate(zip(pts, P)):
        out.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="{4 if k == len(P) - 1 else 2}" class="g-punto"><title>{escape(etiqueta_mes(m))} · {mm(p)} MM$</title></circle>')
        if k % salto == 0:
            out.append(f'<text x="{a:.1f}" y="{H - 10}" text-anchor="middle" class="g-eje">{escape(etiqueta_mes(m))}</text>')
    return mark_safe(f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Ganado menos gastado acumulado">{"".join(out)}</svg>')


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

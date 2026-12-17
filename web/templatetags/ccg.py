"""Formatos de número para las pantallas (formato chileno: punto de miles, coma decimal)."""
from django import template

register = template.Library()


def _miles(n, dec=0):
    s = f'{abs(n):,.{dec}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
    return ('−' if n < 0 and s.strip('0,.') else '') + s


@register.filter
def mm(v, dec=1):
    """Millones de pesos con un decimal: 1.234,5"""
    if v is None or v == '':
        return '—'
    return _miles(float(v) / 1e6, int(dec))


@register.filter
def mm_signo(v):
    """Millones con signo (+/−), para diferencias."""
    if v is None:
        return '—'
    v = float(v)
    if round(v / 1e6, 1) == 0:
        return '0,0'
    return ('+' if v > 0 else '') + _miles(v / 1e6, 1)


@register.filter
def pesos(v):
    if v is None or v == '':
        return '—'
    return '$' + _miles(float(v))


@register.filter
def num_cl(v, dec=2):
    """Número con hasta `dec` decimales, sin ceros de más: 1.016,4 · 968 · 0,25"""
    if v is None or v == '':
        return ''
    s = _miles(float(v), int(dec))
    if ',' in s:
        s = s.rstrip('0').rstrip(',')
    return s


@register.filter
def factor(v):
    """Factor (CF, FR, FD) con dos decimales: 0,99 · 1,15. Sin valor (división por cero): —"""
    return '—' if v is None else _miles(float(v), 2)


@register.filter
def pesos_signo(v):
    """Diferencia en pesos con signo: +1.234 / −1.234 / 0"""
    if v is None:
        return '—'
    v = round(float(v))
    if v == 0:
        return '0'
    return ('+' if v > 0 else '') + _miles(v)


@register.filter
def pct(v, dec=1):
    if v is None:
        return '—'
    return _miles(float(v) * 100, int(dec)) + ' %'


@register.filter
def clase_delta(v):
    """Más proyección = peor (rojo); menos = mejor (verde)."""
    if v is None or round(float(v) / 1e6, 1) == 0:
        return ''
    return 'neg' if v > 0 else 'pos'


@register.filter
def clase_mejora(v):
    """Para el resultado: más = mejor (verde); menos = peor (rojo)."""
    if v is None or round(float(v) / 1e6, 1) == 0:
        return ''
    return 'pos' if v > 0 else 'neg'


@register.filter
def get(d, k):
    return d.get(k) if d else None


def _num(v):
    try:
        return None if v is None or v == '' else float(v)
    except (TypeError, ValueError):
        return None


@register.filter
def resta(a, b):
    a, b = _num(a), _num(b)
    return None if a is None or b is None else a - b


@register.filter
def suma(a, b):
    return (_num(a) or 0) + (_num(b) or 0)


@register.filter
def div_pct(a, b):
    """a / b como porcentaje con un decimal."""
    a, b = _num(a), _num(b)
    return pct(a / b) if a is not None and b else '—'

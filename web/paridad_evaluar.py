"""Paridad entre el evaluador de la pantalla (static/js/ficha.js) y el del servidor (evaluar_formula): misma entrada,
mismo resultado exacto (o error en ambos). Se usa desde web/tests.py si hay Node instalado."""
import json
import random
import re
import subprocess
from pathlib import Path

from proyecciones.servicios import ErrorProyeccion, es_calculo, evaluar_formula

JS = Path(__file__).resolve().parent.parent / 'static' / 'js' / 'ficha.js'
FIJOS = ['', '=', '0', '08', '1.860', '1.860,5', '2.24', '2,24', '=2,24*41000', '1.234.567', '1,234,5', '12.34.5', '5%', '5%%',
         '=(8*7,1*1,6)*1,4', '2351-491', '-5', '+5', '--5', '2*-3', '2**3', '2//3', '1/0', '0/0', '2(3)', '(2)(3)', '()', '*3',
         '3*', 'abc', '1e5', '#', '=1.500*3', '=1,500*3', ' 1 . 860 ', '=  2 , 5 + 1', '100.000.000*0,02', '(((1)))', '1-(-(2))',
         '50%*1.000', '0,1+0,2', '1/3', '7.5%', '999.999.999.999*1.000', '=607,2*39850*1,07', '=242+100', '12,', ',5', '.5']


def aleatorios(n, semilla=7):
    rnd = random.Random(semilla)

    def num():
        x = rnd.choice([rnd.randint(0, 99), rnd.randint(100, 10 ** 9), rnd.random() * 1000])
        estilo = rnd.choice(['simple', 'miles', 'coma', 'punto'])
        if estilo == 'miles' and isinstance(x, int):
            return f'{x:,}'.replace(',', '.')
        if estilo == 'coma':
            return f'{x:.{rnd.randint(1, 4)}f}'.replace('.', ',')
        if estilo == 'punto':
            return f'{x:.{rnd.randint(1, 2)}f}'
        return str(int(x)) if isinstance(x, int) else f'{x:.3f}'.replace('.', ',')

    def expr(d=0):
        if d > 2 or rnd.random() < 0.3:
            return num() + ('%' if rnd.random() < 0.1 else '')
        op = rnd.choice('+-*/')
        e = f'{expr(d + 1)}{op}{expr(d + 1)}'
        return f'({e})' if rnd.random() < 0.3 else e
    return [('=' if rnd.random() < 0.5 else '') + (rnd.choice(['', '-']) + expr()) for _ in range(n)]


def resultados_js(casos):
    fuente = JS.read_text(encoding='utf-8')
    cuerpo = re.search(r'(function evaluar\(texto\) \{.*?)\n  function formulaDe', fuente, re.S).group(1)
    programa = (cuerpo + '\nconst casos = JSON.parse(require("fs").readFileSync(0, "utf8"));\n'
                'console.log(JSON.stringify(casos.map(c => { let v; try { v = evaluar(c); } catch (e) { v = null; } '
                'return [v, esCalculo(c)]; })));')
    r = subprocess.run(['node', '-e', programa], input=json.dumps(casos), capture_output=True, text=True, encoding='utf-8', check=True)
    # JSON de Node escribe 3.6e17 como entero: se vuelve a float (el valor binario es el mismo)
    return [[None if v is None else float(v), c] for v, c in json.loads(r.stdout)]


def resultados_py(casos):
    out = []
    for c in casos:
        try:
            v = evaluar_formula(c)
        except ErrorProyeccion:
            v = None
        out.append([v, es_calculo(c)])
    return out


def diferencias(n=3000):
    casos = FIJOS + aleatorios(n)
    js, py = resultados_js(casos), resultados_py(casos)
    return [(c, a, b) for c, a, b in zip(casos, js, py) if a != b]

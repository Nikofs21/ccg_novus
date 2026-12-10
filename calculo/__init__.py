"""Cálculo de los indicadores por cuenta de costo a partir de una carga (sin tablas propias).

Es el mismo cálculo validado contra los CCG reales (calculo.py de los scripts de Novus). Cualquier cambio se valida con
el test de cuadre (calculo/tests_cuadre.py) antes de aceptarse.
"""
from .motor import CAMPOS, ResultadoCalculo, calcular, calcular_datos, es_imprevistos, es_utilidad  # noqa: F401

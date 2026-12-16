"""Fórmulas del cálculo con datos chicos armados a mano. El cuadre contra CCG reales está en tests_cuadre.py."""
import datetime as dt

from django.test import SimpleTestCase

from .motor import ResultadoCalculo, calcular_datos, ganado_gastado_mensual

D = dt.date


def datos(**hojas):
    base = dict(obra=[dict(mes_cerrado=D(2026, 10, 1), reajuste_metodo='sin reajuste')], cuentas=[], presupuesto=[], adicionales=[],
                gastos=[], oc_lineas=[], sc_lineas=[], inventario=[], ep_obra=[], ajustes=[])
    if 'obra' in hojas:
        base['obra'][0].update(hojas.pop('obra'))
    base.update(hojas)
    return base


class FormulasTest(SimpleTestCase):
    def test_ejecutado_comprometido_gastado_y_dinero_para_comprar(self):
        S, gasto_mes, _ = calcular_datos(datos(
            gastos=[dict(cc='A', monto=100, periodo=D(2026, 9, 1)), dict(cc='A', monto=50, periodo=D(2026, 11, 1))],
            sc_lineas=[dict(cc='A', saldo_pesos=30)], oc_lineas=[dict(cc='A', monto_por_recibir=20)],
            inventario=[dict(cc='A', stock_valorizado=10)]), {'A': 300})
        a = S['A']
        self.assertEqual(a['ejecutado'], 150)
        self.assertEqual(a['comprometido'], 200)       # 150 + 30 + 20
        self.assertEqual(a['gastado'], 90)             # solo hasta el mes cerrado (100) − stock (10)
        self.assertEqual(a['dinero_para_comprar'], 100)
        self.assertEqual(gasto_mes[('A', D(2026, 11, 1))], 50)

    def test_resultado_y_cuenta_de_utilidad(self):
        S, _, info = calcular_datos(datos(
            cuentas=[dict(cc='3010', nombre='Hormigón'), dict(cc='7000', nombre='Utilidad')],
            presupuesto=[dict(cc='3010', presupuesto=1000), dict(cc='7000', presupuesto=400)]), {'3010': 1100})
        self.assertEqual(S['3010']['resultado'], -100)
        self.assertEqual(S['7000']['resultado'], 0)
        self.assertEqual(info['utilidad'], {'7000'})

    def test_stock_fijo_manda_sobre_inventario(self):
        S, _, _ = calcular_datos(datos(inventario=[dict(cc='A', stock_valorizado=500)],
                                       ajustes=[dict(cc='A', campo='stock_fijo', monto=0, periodo=None)]))
        self.assertEqual(S['A']['stock'], 0)

    def test_ajustes_de_gasto_y_de_campo(self):
        S, _, _ = calcular_datos(datos(ajustes=[dict(cc='A', campo='gasto', monto=70, periodo=D(2026, 8, 1)),
                                                dict(cc='A', campo='oc_x_recibir', monto=5, periodo=None)]))
        self.assertEqual((S['A']['ejecutado'], S['A']['gastado'], S['A']['oc_x_recibir']), (70, 70, 5))

    def test_reajuste_proporcional_con_uf_ponderada(self):
        obra = dict(reajuste_metodo='proporcional', uf_base_reajuste=38000, contrato_uf=100, uf_por_facturar=40000)
        ep = [dict(neto_uf=50, neto_pesos=50 * 39000)]  # facturado 50 UF a 39.000; quedan 50 UF a 40.000
        S, _, info = calcular_datos(datos(obra=obra, ep_obra=ep, presupuesto=[dict(cc='A', presupuesto=0, presupuesto_uf=10)]))
        self.assertAlmostEqual(info['uf_ponderada'], 39500)
        self.assertAlmostEqual(S['A']['reajuste'], 10 * (39500 - 38000))

    def test_reajuste_por_factor(self):
        S, _, _ = calcular_datos(datos(obra=dict(reajuste_metodo='factor', reajuste_factor=0.05),
                                       presupuesto=[dict(cc='A', presupuesto=1000)]))
        self.assertAlmostEqual(S['A']['reajuste'], 50)

    def test_adicional_en_uf_usa_uf_ponderada(self):
        obra = dict(contrato_uf=100, uf_por_facturar=40000)
        S, _, _ = calcular_datos(datos(obra=obra, adicionales=[dict(cc='A', monto_pesos=None, monto_uf=2, ganado=0)]))
        self.assertAlmostEqual(S['A']['adicionales'], 80000)


class ResultadoObraTest(SimpleTestCase):
    def test_resultado_final_con_utilidad_e_imprevistos(self):
        # como Castro: venta incluye la utilidad; imprevistos con proyección 154 y 54 ya comprometidos en la cuenta
        r = ResultadoCalculo(cuentas={'3010': dict(presupuesto=1000, proyeccion=950, comprometido=900),
                                      '4092': dict(presupuesto=154, proyeccion=154, comprometido=54),
                                      '7000': dict(presupuesto=100)},
                             gasto_mes={}, orden=[], utilidad={'7000'}, imprevistos={'4092'})
        self.assertEqual((r.venta, r.proyeccion_total, r.resultado_obra), (1254, 1104, 150))
        self.assertEqual(r.imprevistos_disponibles, 100)
        self.assertEqual(r.resultado_final(412), 662)

class GanadoGastadoMensualTest(SimpleTestCase):
    """Filas "ganado" y "gastos" de la hoja CCG (GAN-GAS acumulado), según la regla de ganado de cada CCG."""
    obra = dict(primer_mes=D(2026, 8, 1), mes_cerrado=D(2026, 10, 1))
    gastos = {('A', D(2026, 8, 1)): 100, ('A', D(2026, 9, 1)): 50, ('Z', D(2026, 9, 1)): 999, ('A', D(2026, 11, 1)): 7}

    def test_ep_suma_avance_utilidad_y_gastos_generales_de_contrato_y_adicionales(self):
        ep = [dict(periodo=D(2026, 9, 1), avance_pesos=1000, utilidad_pesos=60, gg_pesos=40, neto_pesos=950),
              dict(periodo=D(2026, 9, 1), avance_pesos=200, utilidad_pesos=None, gg_pesos=None)]  # adicional
        out = ganado_gastado_mensual(dict(self.obra, ganado_mensual='ep'), ep, [], [], self.gastos, ['A'])
        # meses del primero al cerrado; "Z" no es cuenta del CCG y noviembre es posterior al cierre
        self.assertEqual(out, [(D(2026, 8, 1), 0, 100), (D(2026, 9, 1), 1300, 50), (D(2026, 10, 1), 0, 0)])

    def test_produccion_suma_el_ganado_del_mes_de_cada_partida_y_los_ajustes(self):
        avance = [dict(fila_base=5, periodo=D(2026, 8, 1), ganado_mes=300), dict(fila_base=6, periodo=D(2026, 8, 1), ganado_mes=20),
                  dict(fila_base=5, periodo=D(2026, 10, 1), ganado_mes=80, avance_acumulado=0.9)]
        ajustes = [dict(campo='ganado_mes', periodo=D(2026, 10, 1), monto=5), dict(campo='gasto', periodo=D(2026, 10, 1), monto=1)]
        out = ganado_gastado_mensual(dict(self.obra, ganado_mensual='produccion'), [], avance, [], self.gastos, ['A'], ajustes)
        self.assertEqual([g for _, g, _ in out], [320, 0, 85])

    def test_sin_regla_usa_avance_acumulado_por_presupuesto(self):
        avance = [dict(fila_base=5, periodo=D(2026, 8, 1), avance_acumulado=0.25), dict(fila_base=5, periodo=D(2026, 10, 1), avance_acumulado=0.75)]
        out = ganado_gastado_mensual(self.obra, [], avance, [dict(fila_base=5, presupuesto=400)], self.gastos, ['A'])
        self.assertEqual([g for _, g, _ in out], [100, 0, 200])

    def test_ajuste_ganado_mes_no_afecta_las_cuentas(self):
        S, _, _ = calcular_datos(datos(ajustes=[dict(cc='', campo='ganado_mes', periodo=D(2026, 9, 1), monto=5)]))
        self.assertNotIn('', S)

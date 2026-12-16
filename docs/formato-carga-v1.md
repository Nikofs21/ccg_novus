# Formato de carga a la web — v1.0 (01-12-2026)

Contrato entre el CCG y la web: la web importa este archivo y exporta en el mismo formato. Cambiarlo obliga a tocar importación, exportación y cálculos, así que todo cambio sube la versión (`obra.version_formato`).

Probado con los CCG reales de SF (371) y Lira (374) de nov-2026: recalculando desde la carga, los 13 indicadores (presupuesto, reajuste, adicionales, ejecutado, SC por ejecutar, OC por recibir, comprometido, stock, gastado, ganado, proyección, dinero para comprar, resultado) dan diferencia 0 en todas las cuentas, y la UF ponderada coincide con FACT!H4.

- Generador (scripts de Novus, fuera de este repo): `ccg_a_carga.py`, lee el CCG por sus fórmulas, no por posiciones fijas.
- Verificador: `validar_carga.py`, calcula como la web (`calculo.py`) y compara con la hoja CCG.
- Origen: el CCG ya actualizado (no la HT), porque la codificación Novus y los gastos manuales (LR, caja chica, contabilidad, provisiones) solo existen ahí.

## Reglas generales
- Un .xlsx por obra y por carga, hojas de nombre fijo, encabezados en fila 1.
- Montos en pesos salvo columnas `_uf`. (N) número, (F) fecha; el resto texto.
- Códigos siempre texto; cuentas (`cc`) en mayúsculas y sin espacios.
- Columnas vacías se permiten salvo las marcadas como obligatorias.
- `validaciones` trae lo mismo que la web revisará antes de confirmar: **bloquea** (no se puede cargar), **aviso** (se carga, se muestra), **info**.

## Archivo de carga (cada actualización)

### obra (1 fila)
| columna | |
|---|---|
| version_formato | "1.0" |
| codigo_obra · nombre_obra · empresa | obligatorios en la web (el generador los toma de PARAMETROS o del nombre del archivo) |
| fecha_corte (F) | fecha de la carga; obligatoria en la web |
| uf_contrato (N) | FACT "UF Proyecto" |
| contrato_uf (N) · adicionales_uf (N) · otros_uf (N) | UF total = suma de las tres |
| uf_por_facturar (N) · fecha_uf_por_facturar (F) | FACT H3 / L3 |
| uf_ponderada_ccg (N) | FACT H4, solo para control |
| sistema_origen | iConstruye / SAP |
| mes_cerrado (F) | último mes que suma GASTADO |
| primer_mes (F) | primera columna de meses del CCG |
| reajuste_metodo | proporcional · uf_partida · factor · sin reajuste |
| uf_base_reajuste (N) · reajuste_divisor (N) · reajuste_factor (N) | parámetros del método |
| reajuste_formula | fórmula original del CCG, para trazabilidad |
| hoja_presupuesto | hoja de origen (BASE) |
| ganado_mensual | regla de la fila "ganado" de la hoja CCG (agregado 16-12-2026): `ep` (suma estados de pago de FACT; BEFCO) · `produccion` (toma una columna mensual del APU/BASE; LN) · vacío (cargas antiguas). Ver Cálculos → ganado y gastado por mes |

### cuentas
cc · nombre · familia. Si una cuenta aparece dos veces en la hoja CCG se usa la primera y se avisa.

### presupuesto (BASE; se reemplaza completa en cada carga)
fila_base (clave) · corr_partida · codigo · descripcion · unidad · cantidad (N) · precio_unitario (N) · presupuesto (N) · presupuesto_uf (N) · ganado (N) · cc

Partidas abiertas: si un correlativo se repite, el primero conserva su número y los siguientes van como 315.1, 315.2 (aviso para corregirlo también en el CCG).

Opcionales (agregado 12-12-2026; BASE de BEFCO y LN): etapa · subetapa · partida · unidad_partida · cantidad_partida. Agrupan las partidas en la ficha de cuenta como la tabla de la hojita de proyección. La cantidad y unidad de la partida (968 m3 de muro) no son las del insumo (1.016,4 m3 de hormigón). Sin estas columnas la ficha muestra los insumos sin agrupar. No intervienen en el cálculo.

### avance (BASE columnas "% AAAA-MM", acumulado)
corr_partida · fila_base · periodo (F) · avance_acumulado (N) · ganado_mes (N)

- ganado_mes (agregado 16-12-2026, regla `produccion`): monto ganado por la partida en el mes, de la columna del APU/BASE que suma la fila "ganado" de la hoja CCG (B208 "AAAA-MM M" del APU; B213 la del BASE; B218 "AAAA-MM"). avance_acumulado puede venir vacío en esas filas.

### ep_obra (FACT, filas REAL de contrato y adicional)
seccion · n_factura · concepto · fecha (F) · uf_ep (N) · avance_uf (N) · neto_uf (N) · neto_pesos (N) · periodo (F) · avance_pesos (N) · utilidad_pesos (N) · gg_pesos (N)

- avance_pesos · utilidad_pesos · gg_pesos (agregado 16-12-2026): columnas L, O y P de FACT. Su suma es el ganado del mes con la regla `ep` (sin anticipo ni retenciones, a diferencia de neto_pesos).

### adicionales (una fila por adicional)
origen · fila · n_adicional · descripcion · cc · monto_pesos (N) · monto_uf (N) · uf (N) · ganado (N) · nota

Un monto escrito a mano en la columna de adicionales del CCG entra como línea de adicional (origen "escrito en el CCG"), no como ajuste.

### gastos (GASTOS)
fila_ccg · corr (clave) · comp · fecha_emision (F) · documento · codigo · articulo · glosa · unidad · cantidad (N) · rut · proveedor · oc · factura · origen (OC / SC / LR / PR / …) · monto (N) · periodo (F) · cc
- **Bloquea:** corr vacío, o un corr repetido con contenido distinto (los correlativos deben ser estables).
- **Aviso:** cuenta inexistente; EP repetido en la misma cuenta (la web suma); gasto con periodo anterior a primer_mes.
- **Info:** líneas en $0.

### oc_lineas (ROC)
fila_ccg · oc · linea_oc · nombre_oc · fecha · rut · proveedor · codigo · articulo · glosa · cc_iconstruye · estado_linea · unidad · moneda · cantidad_oc (N) · cantidad_recibida (N) · precio_unitario (N) · monto_oc (N) · monto_recibido (N) · estado_oc · precio_unitario_origen (N) · monto_por_recibir (N) · cc · revisar_pu · clave_linea
- clave_linea = oc|linea_oc cuando existe; si no, oc|codigo|glosa|cantidad_oc|precio_unitario (+ |n° de repetición). Historial por línea.
- **SAP:** precio_unitario = monto / cantidad. precio_unitario_origen guarda el "Precio Unitario" del reporte; si difiere más de 1%, revisar_pu = "sí" (posible UF) y la web lo muestra para revisión, con opción de ingresar el valor UF. En iConstruye ambas columnas quedan vacías.

### sc_lineas (SUB)
fila_ccg · nro_sc · n_linea (clave nro_sc + n_linea + cc_iconstruye) · tipo · rut · subcontratista · actividad · glosa · cc_iconstruye · unidad · moneda · monto_pesos (N) · avance_pesos (N) · estado · saldo_pesos (N) · cc
- saldo_pesos = 0 si el subcontrato está cerrado; en SAP se carga por contrato (sin líneas).

### inventario (INV; uno por carga = cierre del mes anterior)
fila_ccg · bodega · codigo · articulo · unidad · stock_valorizado (N) · cc

### ajustes (lo que en el Excel se escribe a mano)
cc · campo · periodo (F) · monto (N) · motivo · evidencia

| campo | efecto en la web |
|---|---|
| presupuesto · ganado · sub_x_ejecutar · oc_x_recibir · stock · gastado | suma `monto` al campo de la cuenta |
| gasto | suma `monto` al ejecutado del `periodo` |
| ganado_mes | sin cuenta (cc vacío), por `periodo`: suma `monto` al ganado del mes. Es lo que la fila "ganado" del CCG agrega fuera de FACT o del APU/BASE (ej. LN 200: `=BASE!CO2+J1`, con J1 escrito a mano). No afecta los indicadores de las cuentas |
| stock_fijo | el stock de la cuenta es `monto` aunque cambie INV (ej. 0 en fierro tras obra gruesa; SF S.03.10.02 = 15.742.272). Se detecta cuando el CCG tiene un valor o una cuenta sin referencias (=0*730) |

evidencia = celda y fórmula del CCG de donde salió. motivo lo completa Novus.

### validaciones
nivel · hoja · detalle

## Cálculos (verificados contra la hoja CCG)
- Ejecutado = Σ gastos (+ ajustes de gasto).
- Comprometido = ejecutado + Σ saldo SC + Σ por recibir OC.
- Stock = Σ inventario, o stock_fijo si existe.
- GASTADO = Σ gastos con periodo ≤ mes_cerrado − stock.
- Ganado = Σ ganado de presupuesto + adicionales (+ ajustes).
- UF total = contrato_uf + adicionales_uf + otros_uf. UF ponderada = (Σ neto_pesos facturado + (UF total − Σ neto_uf facturado) × uf_por_facturar) ÷ UF total.
- Reajuste: proporcional = presupuesto_uf × (UF ponderada − uf_base_reajuste); uf_partida igual con la UF de cada partida; factor = presupuesto × reajuste_factor (LN).
- Dinero para comprar = proyección − comprometido.
- Resultado = presupuesto + reajuste + adicionales − proyección.
- Ganado y gastado por mes (filas "ganado" y "gastos" de la hoja CCG; su diferencia acumulada es GAN-GAS acumulado), desde primer_mes hasta mes_cerrado:
  - ganado `ep` = Σ (avance_pesos + utilidad_pesos + gg_pesos) de los ep_obra del periodo, contrato y adicionales.
  - ganado `produccion` = Σ avance.ganado_mes del periodo.
  - En ambas reglas se suman los ajustes `ganado_mes` del periodo. Sin regla (cargas antiguas): Σ presupuesto × avance acumulado, diferencia mes a mes.
  - gastado = gastos del periodo (con ajustes de gasto) de las cuentas del CCG; los de cuentas que no existen ("Z", "#N/A") no.
- 7000 "Utilidad" (LN) = marcador de utilidad del APU, valor fijo en la web, no es cuenta de costo.

## Archivo de carga inicial (una vez por obra existente)
- **proyecciones_historicas:** cc · periodo (F) · proyeccion (N) · vigente (sí/no)
- **proyeccion_lineas:** cc · origen · seccion · descripcion · unidad · cantidad (N) · precio_unitario (N) · total (N) · formula_excel · formula_cantidad · formula_precio
  - Hojas con precios en UF se convierten a pesos línea por línea. Si el detalle no suma lo del CCG se agrega una línea "Diferencia para cuadrar".
  - formula_cantidad / formula_precio (opcionales, agregado 12-12-2026): el cálculo escrito en la celda de la hojita, solo si es con números (`=2.24*41000`; no `=2351-D12`). Va **sin "="** y **con coma decimal** (`2,24*41000`), porque en la web el punto separa miles. La web lo guarda solo si da exactamente el valor de la celda; si no, entra el valor y se avisa.
- **resumen_mensual** (opcional, obras con hoja RESUMEN; agregado 10-12-2026): periodo (F) · orden (N) · concepto · tipo (venta / gastos / resultado / imprevistos / otro / resultado_final) · monto (N) · formula (solo si es un cálculo con números, sin "=").
- **comentarios_obra** (opcional; agregado 10-12-2026): periodo (F) · texto.

## Cambios respecto de v0.1
- Hoja `ajustes` (antes pendiente), con `stock_fijo`.
- `obra`: version_formato, adicionales_uf, otros_uf, uf_ponderada_ccg, primer_mes, parámetros de reajuste por método.
- `presupuesto`: presupuesto_uf y ganado. `adicionales`: origen, fila, uf, ganado, nota.
- `oc_lineas`: linea_oc, estado_oc, precio_unitario_origen, revisar_pu.
- `sc_lineas`: cc_iconstruye en la clave.
- Fórmula de reajuste confirmada (UF ponderada de FACT!H4).

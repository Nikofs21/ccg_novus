# Decisiones de negocio (acordadas con Nico)

Registro de decisiones tomadas al analizar los CCG reales. Si una decisión cambia, se actualiza aquí con fecha.

## Producto
- La web reemplaza el envío del Excel CCG a los clientes; la obra solo ve la web. Solo Novus exporta, y solo valores (se protege la lógica de cálculo y los registros).
- **Proyecciones:** las decide y edita principalmente la **obra** (administrador de obra), por líneas como la "hojita" de proyección de cada cuenta del CCG (cantidad × precio, total en vivo). Novus también puede editar (ajustes menores, o en pantalla compartida durante la reunión). Cada cambio queda en historial (valor anterior, quién, cuándo, motivo opcional). Solo Novus cierra un período.
- **Permisos por rol**, como en Hugin: cada usuario del cliente puede mirar, comentar o editar según su rol, y ve solo sus obras. Novus (Nico, Danilo y futuros colaboradores) tiene siempre todos los permisos. Solo Novus crea empresas, obras y usuarios.
- **Cargas:** cada carga se guarda completa (foto por carga) y entra como **borrador**; Novus la revisa contra el CCG y la publica, recién ahí la ve el cliente.
- La carga a la web se genera **desde el CCG ya actualizado**, no desde la HT: la codificación de cuentas Novus y los gastos manuales (LR, caja chica, contabilidad, provisiones) solo existen en el CCG.
- La web exporta en el mismo formato de carga (`docs/formato-carga-v1.md`).
- Validaciones de la carga en tres niveles: **bloquea** (no se carga), **aviso** (se carga y se muestra), **info**. Lo "muy fuera de lugar" no debe entrar a la web.
- Se estandariza el CCG (para obras y empresas nuevas y control interno). Formato estándar: hojas CCG, PARAMETROS, BASE, ADIC, GASTOS, ROC, SUB, INV, EP OBRA, LR, AJUSTES.

## Cargas a la web (acordado 07-12-2026)
- Estados: borrador → publicada → reemplazada; **anulada** cuando Novus anula la publicada (con motivo): la anterior vuelve a quedar publicada.
- **Fecha de corte igual o anterior a la publicada: bloquea** (evita cargar sobre una base desactualizada). La única forma de volver a subir una fecha es anular primero la publicada.
- **Gastos contra la carga publicada**, por correlativo:
  - Falta un correlativo publicado → la carga queda en borrador pendiente; Novus confirma con motivo que se eliminó a propósito (queda registrado) y recién ahí se puede publicar.
  - Cambió el contenido → aviso, y cada campo cambiado queda registrado (para mostrar en pantalla qué cambió y en qué carga).
  - Cambios **solo de cuenta**: aviso y **pendientes de revisión** por Novus; no cuentan para el umbral.
  - Más del **2%** de los gastos en común o más de **100** con cambios de contenido → **bloquea** ("parece una base distinta"). Configurable (`CARGA_UMBRAL_CAMBIOS_PCT`, `CARGA_UMBRAL_CAMBIOS_MAX`). Medido en cargas consecutivas reales: 371 = 0,13%, 374 = 0,3% sin contar cambios de cuenta.
- El catálogo de cuentas se actualiza **al publicar** (un borrador descartado no deja rastro).
- **No se guarda el archivo original**, solo los datos: Novus tiene los archivos respaldados.
- Obras terminadas: a futuro, al cargar el CCG de cierre de obra se podrán borrar las cargas anteriores (el último CCG trae todo el historial de gastos); los cierres de período se conservan.
- Código de obra LN: `B200` (no "B-200" ni "200"). El generador lo escribe así.
- **Meses de holgura** (columnas de meses futuros en el CCG, todas las obras): el mes cerrado es el último mes con gastos. La web guarda una fecha de término estimada por obra para saber qué meses mostrar; una obra atrasada se sigue cargando sin problema.

## Identificadores
- **Gastos:** la clave es el correlativo (`corr`). Debe ser estable entre cargas; si un correlativo se reutiliza con contenido distinto, la carga se **bloquea**. Correlativo vacío también bloquea.
- **Partidas de presupuesto abiertas** (correlativo repetido en BASE): la primera conserva el número (315) y las siguientes van 315.1, 315.2…
- **Líneas de OC:** `oc|linea_oc` cuando existe; si no, `oc|codigo|glosa|cantidad|precio` (+ n° de repetición).
- **Líneas de SC:** n° SC + n° línea + cuenta iConstruye. En SAP, un registro por contrato.

## Cálculo
- Ejecutado = Σ gastos. Comprometido = ejecutado + saldo SC + OC por recibir. GASTADO = gastos hasta el mes cerrado − stock.
- Reajuste con UF ponderada (FACT!H4), no la UF del último EP. Métodos: proporcional, UF por partida, factor (LN).
- **7000 "Utilidad" (LN):** marcador de utilidad del APU, no es cuenta de costo. Su resultado es **0** (igual que en el CCG) y la utilidad se muestra aparte; así el resultado de la obra coincide con el Excel. Si el resultado de la obra es negativo, la obra se está "comiendo" la utilidad de estudio. Se reconoce por el nombre "Utilidad"; es la única cuenta así (BEFCO no informa la utilidad a las obras). (09-12-2026)
- **Gastos con período sin columna de mes en el CCG** (ej. una fecha mal tipeada, anterior al primer mes): el CCG no los suma y la web sí; la carga lo informa con un aviso.
- **Estado de líneas:** "Cerrada" y "Cancelada" (SAP) = nada por recibir (0), igual que iConstruye.
- **Subcontrato cerrado o estado R:** saldo 0.
- **Inventario:** uno por carga (cierre del mes anterior; en BEFCO se carga en la primera reunión del mes, en LN siempre). La cuenta de cada código sale de la OC más reciente; que un código tenga varias cuentas en el tiempo es correcto.
- **Stock escrito a mano en el CCG** (ej. 0 en fierro tras obra gruesa, o un valor como S.03.10.02 en SF) es correcto y persiste: ajuste `stock_fijo`.
- **Adicionales escritos a mano** en la columna del CCG se cargan como líneas de adicional.
- **Precio unitario SAP:** a veces no está en pesos por unidad (UF). Se usa monto ÷ cantidad, se guarda el original y la web lo marca para revisión, con opción de ingresar el valor UF.
- **Subcontratos VARIOS** (más de una cuenta entre sus líneas): el EP se codifica a mano revisando el EP en iConstruye. La carga lo trae con la cuenta escrita.

## Actualización del CCG (fuera de la web, scripts de Novus)
- HT cruda → HT Novus → CCG actualizado, automatizado para BEFCO (probado en SF y Lira). Queda manual: codificar líneas nuevas de ROC y SUB, EP VARIOS, proyecciones, mes cerrado, FACT/EP obra, LR, ganado.
- Lo nuevo de cada carga se marca con relleno (tema 7, tinte 80%) en el correlativo de GASTOS y en la cuenta de las líneas nuevas de ROC/SUB; se quita la marca de la carga anterior.
- Recepciones sin OC que se anulan entre sí entran con "-" si son nuevas.
- Controles que detienen la actualización: cobertura (>1% de lo ya cargado ausente en la HT), filas duplicadas en mov bdga, hojas o encabezados faltantes. Aviso si lo nuevo supera 3× el promedio mensual.
- LN: en el libro mayor, lo que da #N/D al buscar contra el libro anterior es lo nuevo a revisar; "k" = ya cargado.

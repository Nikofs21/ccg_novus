# Decisiones de negocio (acordadas con Nico)

Registro de decisiones tomadas al analizar los CCG reales. Si una decisión cambia, se actualiza aquí con fecha.

## Prioridades y alcance (acordado 11-12-2026)
- Objetivo: que la obra interactúe con Novus solo por la web (dejar de ser "los asesores del Excel" y de mandar archivos de ida y vuelta). El Excel sigue para control interno de Novus.
- **"Igual que el CCG" = la misma información y los mismos números, no la misma forma.** Se muestra mejor que en Excel, pero lo que las constructoras reconocen se mantiene parecido: la hojita de proyección se ve como en el Excel (prototipo) y **le faltan las partidas del presupuesto de la cuenta** al lado, como en las hojas de proyección del CCG.
- **Día 1:** pasar del CCG "normal" (actualizado a mano) al CCG de carga y a la web, para BEFCO y LN. La actualización automática del CCG (HT → CCG) es para ganar tiempo; Nico puede seguir haciéndola a mano.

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

## Proyecciones, cierres y comentarios (acordado 09-12-2026)
- El objetivo es que la obra deje el Excel: **desde la carga inicial, la proyección vive solo en la web**. El Excel queda solo para traspasar los datos nuevos (gastos, OC, SC, inventario) hasta que exista una conexión directa con SAP / iConstruye. Las cargas siguientes no tocan la proyección; la vista previa solo avisa si el CCG difiere.
- Toda cuenta tiene **monto directo** y puede tener su **hojita** (líneas cantidad × precio). Con líneas, la proyección es la suma de las líneas; sin líneas, el monto directo.
- **Carga inicial** (una vez por obra existente, después de su primera carga publicada; como el traspaso de App Script a Hugin): solo las hojitas del CCG entran como líneas; el valor solo y la suma escrita en la celda (`=a+b`, sin descripción: no es detalle) entran como monto directo, con la fórmula anotada en el historial. En LN no hay hojitas: todo entra como monto directo. Bloquea si el detalle no suma la proyección vigente o si trae cuentas que no existen. Cada mes anterior de proyección del CCG queda como **cierre histórico** (solo proyecciones). Obras nuevas: sin carga inicial, todo nace en la web.
- **Cierre:** uno por obra y mes; guarda los 13 indicadores y las líneas de cada cuenta. Se puede anular (Novus, con motivo) y volver a cerrar; nunca se sobrescribe.
- **Comentarios:** solo Novus. Editar guarda la versión anterior; borrar lo oculta. El historial queda a mano, no visible por defecto.

## Resultado final de la obra (acordado 10-12-2026)
- **Resultado final = resultado (venta − proyección) + imprevistos disponibles + otros conceptos de la obra.** Es la fila "Resultado Final" de la hoja RESUMEN de LN (Castro nov-2026: 17 + 154 + 412 = $584 MM). En BEFCO, sin imprevistos ni conceptos, es la suma de los resultados de las cuentas.
- Venta = presupuesto + reajuste + adicionales de todas las cuentas, incluida la Utilidad.
- **Imprevistos disponibles = proyección de la cuenta "Imprevistos" − su comprometido.** Cubre las dos formas de usarlos (traspasar proyección a otra cuenta, o cargar gastos/OC/SC directo a la cuenta) y la mezcla de ambas.
- **Otros conceptos** (reajuste de contrato, reajuste mensual, estimación de reajuste, provisiones…): cada obra tiene los suyos. Viven en la web, los edita Novus con historial y el monto se puede escribir como cálculo (=1500000000*0.02, %), igual que en el Excel. Se guardan en cada cierre. Que la web calcule el reajuste de contrato con los EP e IPC (hoja REAJUSTE) queda para después.
- Carga inicial de obras con RESUMEN: el resultado final de cada mes y los comentarios del mes ("principales variaciones", "notas") quedan en los cierres históricos y como comentarios de obra; los conceptos del mes vigente pasan a la web. Si el RESUMEN suma algo que la web calcula distinto, queda un concepto "Diferencia … con el RESUMEN" a la vista.
- **Comentarios de obra por mes**, para todas las obras de todas las empresas (solo Novus).
- Historial del resultado: LN lo trae de la hoja RESUMEN; BEFCO de las filas "Resultado" y "Venta" que hay sobre cada columna de proyección de la hoja CCG (corregido 10-12-2026: esos datos sí existen; antes se había decidido partir desde el primer cierre en la web).
- Se muestran **los dos números**: el **resultado** (venta − proyección) y su **variación respecto del mes anterior** (celda BN1 del CCG de BEFCO: resultado actual − resultado del cierre anterior). En LN además el **resultado final** (con imprevistos y otros conceptos) y su variación.

## Pantallas (acordado 10-12-2026)
- Mismo marco y diseño que Hugin (barra superior, menú, colores Onio, letra Inter Tight, íconos Tabler): LN ya usa Hugin y BEFCO podría usarlo; no deben parecer productos distintos. Contenido del prototipo aprobado con Danilo.
- "Para revisar en la reunión": comprometido mayor que proyección y SC con saldo bajo (5 %) son alertas; los cambios de proyección desde el último cierre son información (siempre hay cambios), con las 5 cuentas que más cambiaron.
- ~~El ganado por mes sale del avance de cada partida (BASE/APU) × presupuesto~~ (corregido 16-12-2026: no es lo que hace el CCG). El ganado por mes sigue la fila "ganado" de la hoja CCG de cada obra: en BEFCO ("avance EP") son los estados de pago reales del mes (avance + utilidad + gastos generales, contrato y adicionales); en LN ("avance PRODUCCIÓN") es la columna mensual del APU/BASE que suma esa fila. El gastado, los gastos del mes de las cuentas del CCG. Así el GAN-GAS acumulado es el del Excel, y se valida mes a mes en el cuadre contra los CCG reales.
- **Gráfico GAN-GAS por mes** (acordado 16-12-2026): parte en el primer mes con avance (ganado); los gastos de los meses anteriores no se muestran como mes, pero entran al gastado del acumulado (así el acumulado sigue igual al Excel). Al pasar el mouse, una tarjeta con el mes: ganado, gastado, GAN-GAS del mes y acumulado, utilidad de obra y, en obras en UF (BEFCO), utilidad de la empresa. Las utilidades son las presentadas en el cierre de cada mes (congeladas); el mes cerrado de la carga, si aún no se cierra, va con los valores de hoy. La tarjeta (`static/js/graficos.js`) sirve para cualquier gráfico futuro.
  - Utilidad de obra = venta (presupuesto + reajuste + adicionales) − proyección de gastos a término (la tarjeta "Resultado").
  - Utilidad de la empresa (BEFCO) = UF del contrato + adicionales (FACT!G4) × UF promedio (FACT!H4) − proyección de gastos a término. Se guarda en cada cierre hecho en la web. La de los cierres anteriores se carga desde la hoja "Datos" del CCG (fila "UT Befco", mes a mes) con `manage.py cargar_utilidad_empresa`; como control, la "UT Obra" de esa hoja debe ser igual al resultado del cierre de la web, o no se carga nada (18-12-2026: FDA 3 cierres y Lira 14, todos cuadrados). En LN solo se muestra la de obra.
  - Se muestra solo si la empresa la tiene activada (`Empresa.muestra_utilidad`, activada por defecto) y la obra tiene contrato en UF; la línea y la fila llevan el nombre de la empresa ("Utilidad BEFCO").
- **Gráfico "Seguimiento utilidades y GAN-GAS"** (acordado 18-12-2026), como el de la hoja Gráficos del CCG, aparte del GAN-GAS por mes: una línea por indicador (utilidad de obra, utilidad de la empresa si corresponde y GAN-GAS acumulado), un punto por cierre más el mes en curso, para ver la tendencia; misma tarjeta al pasar el mouse. Verificado contra la hoja "Datos" de FDA y Lira: iguales en todos los meses. Si se ve mejor junto al GAN-GAS por mes, se junta.
- Mensual / Acumulado cambia el gráfico sin recargar la página (antes volvía al inicio).
- Rojo y verde en las celdas de las tablas (FD, FR, Δ cierre ant.) quedaban en negro: lo corrige `contraste.css` (18-12-2026).
- **Confirmaciones con ventana propia** (acordado 18-12-2026), no la del navegador: `static/js/confirmar.js` (estilo de las ventanas de Hugin). Toda confirmación nueva usa `confirmar({...})` o `data-confirmar` en el botón.
- **Distribución de espacios** (acordado 18-12-2026; en notebook las cuentas y la hojita partían bajo la mitad de la pantalla): título y recuadro de la carga en la misma línea; filtros de Cuentas en una fila; tarjetas del resumen en una fila y las de la ficha más bajas. En Cuentas la tabla ocupa el alto que queda en la pantalla y se desplaza por dentro, con los encabezados y las columnas Cuenta y Nombre fijos. En la ficha, el encabezado de la hojita queda fijo al bajar por la página y el de las partidas queda pegado al borde de su recuadro. La hojita y las partidas van lado a lado desde 1250 px de ancho (más angosto, una debajo de la otra).
- Sin avisos de inicio de sesión ("Iniciaste sesión correctamente…"): se acumulaban y aparecían en la ficha (acordado 18-12-2026).
- Cuentas recuerda las familias abiertas y la posición en la tabla al ir a una cuenta y volver (por obra, mientras la pestaña esté abierta; con un filtro activo no se recuerda). Con esto se cierra la revisión visual del MVP (18-12-2026); lo que sigue son funciones nuevas.
- Las pantallas ocupan todo el ancho de la ventana, sin tope (acordado 16-12-2026): el CCG es sobre todo tablas anchas y en monitores externos el tope de 1600 px dejaba espacio vacío a los lados.
- Revisión con Danilo (acordado 16-12-2026): la tarjeta del resumen dice "Proyección de gastos a término" (la tabla del resultado final queda igual). Las familias de Cuentas son colapsables y parten cerradas (abiertas si hay un filtro). Más contraste para monitores externos: fondo gris, tarjetas y paneles blancos con borde, líneas y textos secundarios más oscuros (todo en `static/css/contraste.css`).
- **Factores por cuenta, familia y obra** (acordado 17-12-2026), como en la hoja CCG: CF (factor de costo) = proyección / (presupuesto + adicionales), sin reajuste; FR (factor de rendimiento) = gastado / ganado; FD (factor de desviación) = FR / CF. En familias, con las sumas. Rojo: FD mayor que 1, o FR mayor que el CF (un CF sobre 1 es normal en algunas cuentas). Sin denominador se muestra "—" (el Excel muestra 0). Columnas en Cuentas y tarjeta en la ficha (CF y FD cambian en vivo al editar la hojita). Verificado contra las columnas del Excel en las 6 obras: igual en todas las cuentas, salvo B209, cuyo CCG divide el CF solo por el presupuesto (cuenta 5000, con adicionales y sin presupuesto: Excel 0, web 1,00).
- **Nunca se muestran pesos con decimales** (acordado 16-12-2026): en la hojita, precio unitario y monto directo se ven sin decimales; el valor guardado no cambia. Las cantidades sí llevan decimales.

## Ficha de cuenta (acordado 12-12-2026)
- La herramienta es principalmente para computador; en celular se ve, pero ordenada en una columna.
- **Partidas del presupuesto siempre a la mano** al lado de la hojita (debajo en pantallas chicas), para que el administrador de obra sepa qué incluye la cuenta que proyecta. Como la tabla de la hojita del CCG: etapa › subetapa › partida (con su cantidad y unidad) › insumos con su presupuesto. Al final presupuesto, reajuste, adicionales y el total, que calza con el indicador.
- **Hojita como en el Excel:** secciones, líneas, totales en vivo. Cantidad y precio aceptan cálculos (`=2,24*41000`), con coma decimal y punto de miles; el cálculo se guarda y se muestra su resultado. La carga inicial trae los cálculos numéricos del CCG (`=2351-D12`, con referencia a otra celda, entra como valor).
- **Ningún número guardado distinto del que vio el usuario:** la pantalla calcula para mostrar, pero el servidor recalcula cada línea al guardar y no guarda nada si un total no coincide. El evaluador de la pantalla es copia exacta del servidor (test de paridad con 3.000 expresiones al azar).
- Cuenta sin hojita: monto directo (también acepta cálculo). "Armar hojita" convierte el monto en la primera línea, sin cambiar la proyección. Al quitar todas las líneas vuelve a monto directo (en 0).
- "Dejar dinero para comprar en 0" ajusta el borrador en pantalla (línea de ajuste o monto); se guarda con el resto.
- Insumos de las partidas con cantidad, unidad y P.U. (acordado 16-12-2026); en la partida no va P.U. La cantidad es presupuesto ÷ P.U. (en LN la del BASE es por unidad de partida), así cantidad × P.U. da el presupuesto; con precios distintos el P.U. es el promedio ponderado.
- **Traspasar a la hojita** (acordado 16-12-2026): botón en las partidas que agrega a la hojita una sección "Presupuesto" con los insumos de la cuenta (el mismo insumo de distintas partidas se junta si tiene igual unidad y P.U.; sin precio, 1 gl por su presupuesto). Cantidad × P.U. = presupuesto. Pide confirmación con el monto que se agrega; si la hojita era monto directo, el monto pasa a ser una línea. No se guarda hasta "Guardar proyección". No aparece en cuentas de mano de obra (BEFCO "O…", LN "6…"): la mano de obra va a su subcontrato o a su cuenta. Las líneas quedan con origen "presupuesto".
- Pestañas: comprometido (SC con avance y saldo, OC por recibir, con sus líneas), gastos por mes (clic en un mes → sus gastos), cierres e historial (antes y después de cada cambio).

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
- **Verificación 11-12-2026** (casos de prueba BEFCO 371 y 374, contra la actualización a mano): HT generada idéntica a la HT Novus; ROC y SUB idénticos (las líneas nuevas quedan #N/D para codificar); GASTOS igual salvo EP VARIOS (a mano, como está acordado). El script además evitó dos errores del proceso manual (correlativos repetidos y una recepción omitida). CCG real de Lira 11-12 → carga: diferencia 0 en los 13 indicadores.
- Saldo de SUB (col AC) escrito a mano: el script lo conserva **en su misma línea (por clave)** y lo lista en pendientes ("SUB saldo a mano"). A mano quedaba en la misma fila y caía sobre otra línea al entrar líneas nuevas.
- Recepción + contrapartida cuya OC + código no está en ROC y que suman 0: el script las pasa a "-", como Nico. Las que no se anulan siguen en pendientes para corregir la OC.
- Los scripts necesitan openpyxl y lxml (`_scripts/requirements.txt`); el entorno de Python va fuera de OneDrive (instrucciones en ese archivo).
- **Pendiente (al final del proyecto):** los scripts de automatización se mueven a una carpeta fija desde donde Bifrost (programa de Nico) los ejecuta con un clic. Se define cuando se sepa de dónde los tomará Bifrost.

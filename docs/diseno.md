# Diseño técnico — v1 (acordado 02-12-2026)

Base: prototipo aprobado con Danilo (resumen, cuentas de costo, ficha de cuenta con proyección por líneas, carga, cierre y exportación, historial), `docs/decisiones.md` y `docs/formato-carga-v1.md`. Permisos y login replicados de Hugin (`ac_system`), simplificados a lo que esta app necesita.

## 1. Apps

| app | contiene |
|---|---|
| `acceso` | Usuario, roles, permisos, membresías por obra, login con Google |
| `obras` | Empresa, Obra, Cuenta (catálogo estable por obra) |
| `cargas` | Carga (foto completa) y su detalle; importación, validaciones, exportación |
| `proyecciones` | Proyección por cuenta (líneas o monto directo), historial de cambios, cierres, comentarios |
| `calculo` (módulo, sin tablas) | el `calculo.py` validado contra los CCG: indicadores por cuenta a partir de una carga + proyecciones |
| `web` | vistas y plantillas (Django + HTMX), estilo visual de Hugin |

## 2. Acceso (como Hugin, simplificado)

- **Usuario**: email (login), nombre, apellido, `es_novus` (acceso total a todo, siempre; equivale a `is_novus_super` de Hugin), activo.
- **Login solo con Google** (django-allauth), sin registro público: solo entra quien Novus creó antes (mismos adaptadores de Hugin).
- **Rol**: nombre, código. Roles base de clientes (acordado 02-12-2026):
  - **Administrador de obra** y **Oficina técnica**: mismos permisos (ven su obra, editan proyecciones); son roles distintos para diferenciarlos en el historial.
  - **Gerencia**: solo lectura; puede ver varias obras de su empresa.
  - Se pueden agregar roles después sin cambiar código, asignándoles permisos desde el panel.
- **Permiso**: catálogo definido en código (como `PERMISSION_CODES` de Hugin) y **RolPermiso** para asignarlos a cada rol desde el panel:
  - `obra.ver`, `proyeccion.editar`, `historial.ver`, `detalle.ver` (detalle línea a línea de gastos, OC y SC).
  - Hoy todos los roles de cliente tienen `detalle.ver`; existe como permiso separado para que un rol futuro pueda ver solo totales sin rehacer pantallas.
  - Solo Novus, sin permiso asignable: crear empresas, obras y usuarios; cargas; publicar; cerrar período; exportar; comentar.
- **MembresiaObra**: usuario, obra, rol, activa, otorgada_por, desde/hasta. Un usuario cliente ve solo las obras donde tiene membresía.
- Por ahora sin excepciones por usuario (overrides de Hugin); se agregan si se necesitan.
- **Sesión de 12 horas**: después hay que volver a entrar (con Google es un clic).

### Registro de accesos y uso (respaldo ante reclamos por uso de la plataforma)
- **RegistroIngreso**: cada inicio de sesión (usuario, fecha y hora, IP, navegador) y cada intento fallido (correo intentado, motivo; ej. cuenta de Google no registrada).
- **UsoDiario**: una fila por usuario, obra y día: primera y última visita, páginas vistas y fichas de cuenta abiertas. No se guarda cada clic.
- Los cambios de proyección ya quedan en el historial (quién, cuándo, qué).
- Pantalla "Uso de la plataforma" (solo Novus), por obra: usuario, rol, último ingreso, días con actividad en los últimos 30, proyecciones guardadas; y quiénes nunca entraron o llevan más de X días sin entrar.
- Recomendación: que los términos de uso o el contrato digan que la plataforma registra los accesos.

## 3. Obras

- **Empresa**: nombre, código, activa.
- **Obra**: empresa, código (371, B200), nombre, sistema_origen (iConstruye/SAP), estado, fecha inicio/término contractual y **término estimado** (lo actualiza Novus si la obra se atrasa; define los meses que se muestran, sin bloquear nada si se pasa).
- **Cuenta**: obra, cc, nombre, familia, orden (fila del CCG, para exportar en el mismo orden), activa. Es el catálogo estable al que se cuelgan proyecciones, comentarios y cierres. Cada carga lo actualiza: agrega cuentas nuevas, actualiza nombres y avisa si una cuenta con proyección deja de venir.

## 4. Cargas (foto completa por carga)

- **Carga**: obra, fecha_corte, mes_cerrado, primer_mes, version_formato, nombre del archivo (el archivo no se guarda), estado (**borrador → publicada → reemplazada**, o **anulada**), carga contra la que se comparó, pendiente de confirmar eliminaciones, subida/publicada/anulada por y en, y los parámetros de `obra` del formato (UF de contrato, UF total por partes, UF por facturar, método de reajuste y sus parámetros, uf_ponderada_ccg para control).
- Detalle, una tabla por hoja del formato v1, todas con `carga` (FK) y `cc` (texto, con índice carga+cc):
  CuentaCarga · PartidaPresupuesto · AvancePartida · EpObra · Adicional · Gasto · LineaOC · LineaSC · Inventario · Ajuste · Validacion (de la web y del generador).
- **CambioGasto** (correlativo, campo, antes, después; los cambios solo de cuenta quedan pendientes de revisión) y **EliminacionGasto** (gasto publicado que ya no viene, con la confirmación de Novus). Reglas en `docs/decisiones.md` → Cargas a la web.
- Solo una carga **publicada** por obra a la vez; al publicar una nueva, la anterior queda **reemplazada** (sigue consultable y exportable).
- El cliente ve siempre la última publicada. Novus puede ver un borrador antes de publicarlo.

### Flujo de carga (solo Novus)
1. Subir el .xlsx de carga (mientras no exista la pantalla: comando `importar_carga`).
2. Leer y validar (`cargas/importador.py`): lo que **bloquea** impide seguir; avisos e info se muestran; si faltan gastos publicados, queda pendiente de confirmación.
3. Vista previa contra la carga publicada: gastos nuevos/cambiados/eliminados, OC y SC nuevas o cerradas, cuentas nuevas, totales por indicador; y comparación de la proyección del CCG con la de la web (solo aviso, la web manda).
4. Confirmar → **borrador**: Novus revisa los indicadores contra el CCG.
5. Publicar → el cliente la ve.

La **carga inicial** (una vez por obra) además trae `proyecciones_historicas` y `proyeccion_lineas`: crea las proyecciones de la web y los cierres históricos.

## 5. Proyecciones

- **Proyeccion** (una por cuenta): cuenta, monto_directo, total (guardado para consultas rápidas), versión (para detectar ediciones simultáneas), actualizada_por/en.
  - Si tiene líneas, total = Σ cantidad × precio. Si no tiene líneas, total = monto_directo (cuentas que no valen una hojita; Pareto).
- **LineaProyeccion**: proyeccion, sección, orden, descripción, unidad, cantidad, precio_unitario.
- **CambioProyeccion** (historial): proyeccion, usuario, rol del usuario en ese momento, fecha, total_anterior, total_nuevo, motivo (opcional), origen, copia de las líneas antes y después.
  - origen es automático: si guarda Novus = "en reunión"; si guarda la obra = "entre reuniones".
- **Edición**: se edita en pantalla con totales en vivo; nada queda hasta "Guardar proyección" (con motivo opcional). Si otro usuario guardó la misma cuenta mientras tanto, se avisa en vez de pisar.
- "Dejar dinero para comprar en 0": agrega o ajusta una línea para que proyección = comprometido.
- Desde la carga inicial, la proyección vive en la web. Las cargas siguientes no la tocan.

### Cierre de período (solo Novus)
- **Cierre**: obra, periodo, carga (la publicada a ese momento), cerrado_por/en.
- **CierreCuenta**: cierre, cuenta, proyección, **todos los indicadores de la cuenta a ese momento** (presupuesto, reajuste, adicionales, gastado, OC, SC, comprometido, ganado, stock, dinero para comprar, resultado) y las **líneas de proyección** (copia).
- No bloquea nada: después del cierre se sigue proyectando y los cambios cuentan para el próximo. El cierre es la "versión del Excel de esa fecha": se puede abrir y exportar tal cual.

### Comentarios
- **Comentario**: obra, cuenta, autor (Novus), fecha, texto. Lista con fecha por cuenta (como un acta que crece, no una nota que se sobrescribe); los ven todos los usuarios de la obra; solo Novus escribe, edita o borra. **VersionComentario** guarda el texto anterior de cada edición; borrar solo oculta.
- Cierres históricos (de la carga inicial) y anulación de cierres: ver `docs/decisiones.md` → Proyecciones, cierres y comentarios. Código en `proyecciones/servicios.py` y `proyecciones/carga_inicial.py`.

## 6. Cálculo

- `calculo.calcular(carga, proyecciones)` → indicadores por cuenta y totales de obra. Es el `calculo.py` validado (SF y Lira: diferencia 0 en los 13 indicadores).
- Se calcula en vivo (son sumas sobre una carga; rápido) y se guarda en `CierreCuenta` al cerrar.
- **Test obligatorio** (`calculo/tests_cuadre.py`): importa cada carga real de `CARGAS_PRUEBA_DIR` (fuera del repo) y compara cuenta por cuenta los 13 indicadores y la UF ponderada contra los valores de la hoja CCG. Esos valores los genera `validar_carga.py` (scripts de Novus) en `referencias/`, así la lectura del CCG vive en un solo lugar. Si un cambio rompe el cuadre, el test falla.

## 7. Exportación (solo Novus)

- **Carga completa** en formato v1, desde cualquier carga (publicada, reemplazada o cierre), con la proyección de la web.
- **Proyección para el CCG interno**: columna lista para pegar (como en el prototipo: suma visible por cuenta y =SUM por familia) y detalle de líneas por cuenta.
- Solo valores, nunca la lógica de cálculo.

## 8. Pantallas (las del prototipo)

Resumen de obra · Cuentas de costo (familias, columnas configurables, filtros de alerta) · Ficha de cuenta (KPIs, detalle de proyección por líneas, pestañas comprometido/presupuesto/gasto mensual/cierres, historial y comentarios) · Carga (Novus) · Cierre y exportación (Novus) · Historial · Panel de administración (empresas, obras, usuarios, roles).

## 9. Fuera del MVP
LR, notificaciones, excepciones de permiso por usuario, dashboards multi-obra, edición de gastos/OC/SC en la web (solo vienen de la carga).

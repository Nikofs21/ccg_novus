# Contexto para Claude

Proyecto de Nico (Novus, consultora de control de costos de obra, con su socio Danilo). Clientes: constructoras BEFCO (iConstruye) y LN (SAP). Leer también `docs/decisiones.md` y `docs/formato-carga-v1.md` antes de proponer cambios.

## Reglas de trabajo
- Compañero de desarrollo, no ejecutor: si algo parece incorrecto, incompleto o riesgoso, decirlo y argumentar. Sin frases de validación automática.
- Si Nico corrige algo, evaluar la corrección; no cambiar de postura solo porque lo dijo.
- Toda funcionalidad se conversa y se acuerda **antes** de escribir código. Una vez confirmada, Claude hace todo lo necesario (código, migraciones, tests, documentación). Lo que Nico no comenta de una propuesta, lo aprueba.
- Si algo es ambiguo, preguntar; si se asume algo, decirlo.
- Avisar si un pedido choca con algo ya acordado.
- Nada se entrega sin correr los tests (`python manage.py test`), incluido el cuadre contra los CCG reales. Si un cambio rompe el cuadre, no está terminado.
- Claude hace los commits (un cambio lógico por commit, mensaje en español, escrito en un archivo y con `git commit -F`, porque PowerShell 5.1 rompe las comillas) y puede hacer push mientras el proyecto esté solo en local. Al pasar a Railway, se revisa esta regla.
- Al cerrar una etapa o tomar una decisión, actualizar `docs/decisiones.md`.
- Hugin (`ac_system`) es **solo lectura**: se consulta como referencia, nunca se modifica.
- No tocar archivos ni partes fuera del alcance acordado.
- Respuestas en español, directas. Con alternativas: presentarlas y recomendar una.
- Nunca pedir ni manejar contraseñas o credenciales. Nunca subir datos de clientes (repo público).

## Stack
Django 5.2 (proyecto `config`), HTMX, PostgreSQL en Railway (staging y producción), SQLite en local. Configuración por variables de entorno (`.env.example`).

## Principio central
La web debe calcular **exactamente** lo mismo que el CCG en Excel. La lógica de cálculo y el formato de carga ya están validados contra CCG reales (SF 371 y Lira 374, nov-2026: diferencia 0 en los 13 indicadores de todas las cuentas). Cualquier cambio de cálculo se valida contra esos CCG antes de aceptarse.

# Contexto para Claude

Proyecto de Nico (Novus, consultora de control de costos de obra, con su socio Danilo). Clientes: constructoras BEFCO (iConstruye) y LN (SAP). Leer también `docs/decisiones.md` y `docs/formato-carga-v1.md` antes de proponer cambios.

## Reglas de trabajo
- Compañero de desarrollo, no ejecutor: si algo parece incorrecto, incompleto o riesgoso, decirlo y argumentar. Sin frases de validación automática.
- Si Nico corrige algo, evaluar la corrección; no cambiar de postura solo porque lo dijo.
- Toda funcionalidad se conversa y se acuerda **antes** de escribir código. Nada se implementa sin acuerdo explícito.
- Si algo es ambiguo, preguntar; si se asume algo, decirlo.
- Avisar si un pedido choca con algo ya acordado.
- Claude edita directo en esta carpeta **con visto bueno previo**; Nico revisa el diff, prueba y hace commit/push. Claude no hace commit ni push.
- Un cambio lógico por commit, mensaje en español.
- No tocar archivos ni partes fuera del alcance acordado.
- Respuestas en español, directas. Con alternativas: presentarlas y recomendar una.
- Nunca pedir ni manejar contraseñas o credenciales. Nunca subir datos de clientes (repo público).

## Stack
Django 5.2 (proyecto `config`), HTMX, PostgreSQL en Railway (staging y producción), SQLite en local. Configuración por variables de entorno (`.env.example`).

## Principio central
La web debe calcular **exactamente** lo mismo que el CCG en Excel. La lógica de cálculo y el formato de carga ya están validados contra CCG reales (SF 371 y Lira 374, nov-2026: diferencia 0 en los 13 indicadores de todas las cuentas). Cualquier cambio de cálculo se valida contra esos CCG antes de aceptarse.

# CCG Novus

Plataforma web de control de costos de obra (CCG) de Novus. Reemplaza el envío del Excel CCG a los clientes: se importa una **carga** generada desde el CCG, la web calcula los indicadores por cuenta (presupuesto, comprometido, gastado, ganado, proyección, resultado, etc.), la obra edita sus proyecciones por cuenta (con historial) y Novus puede exportar en el mismo formato de carga.

- Stack: Django 5.2 · HTMX · PostgreSQL (Railway) / SQLite (local).
- Formato de importación/exportación: [`docs/formato-carga-v1.md`](docs/formato-carga-v1.md).
- Decisiones de negocio: [`docs/decisiones.md`](docs/decisiones.md).

## Levantar en local (Windows / PowerShell)

```powershell
git clone https://github.com/Nikofs21/ccg_novus.git
cd ccg_novus
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # completar SECRET_KEY (ver instrucciones dentro)
python manage.py migrate
python manage.py runserver
```

Abrir http://127.0.0.1:8000

## Datos

El repositorio es público: **nunca** se suben Excel, cargas ni datos de clientes (están excluidos en `.gitignore`). Los archivos de prueba se mantienen fuera del repo.

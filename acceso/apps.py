from django.apps import AppConfig


class AccesoConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'acceso'
    verbose_name = 'Acceso'

    def ready(self):
        from . import signals  # noqa: F401  (registro de ingresos)

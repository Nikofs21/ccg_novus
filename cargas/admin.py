"""Admin de solo lectura: las cargas se suben, publican y anulan con el flujo de carga (por ahora, el comando
importar_carga), nunca editando registros a mano."""
from django.contrib import admin

from .models import CambioGasto, Carga, EliminacionGasto, Gasto, LineaOC, LineaSC, Validacion


class SoloLectura:
    def get_readonly_fields(self, request, obj=None):
        # todo de solo lectura (incluye los campos automáticos, como fechas de creación, que el formulario no admite)
        return self.fields or [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ValidacionInline(SoloLectura, admin.TabularInline):
    model = Validacion
    fields = ('origen', 'nivel', 'hoja', 'detalle')
    extra = 0


class CambioGastoInline(SoloLectura, admin.TabularInline):
    model = CambioGasto
    fields = ('corr', 'campo', 'antes', 'despues', 'pendiente_revision', 'revisado_por', 'revisado_en')
    extra = 0


class EliminacionGastoInline(SoloLectura, admin.TabularInline):
    model = EliminacionGasto
    fields = ('corr', 'contenido', 'motivo', 'confirmada_por', 'confirmada_en')
    extra = 0


@admin.register(Carga)
class CargaAdmin(SoloLectura, admin.ModelAdmin):
    list_display = ('obra', 'fecha_corte', 'estado', 'pendiente_confirmar_eliminaciones', 'subida_por', 'subida_en', 'publicada_en')
    list_filter = ('estado', 'obra__empresa', 'obra')
    inlines = [ValidacionInline, CambioGastoInline, EliminacionGastoInline]


@admin.register(Gasto)
class GastoAdmin(SoloLectura, admin.ModelAdmin):
    list_display = ('corr', 'fecha_emision', 'proveedor', 'documento', 'origen', 'monto', 'periodo', 'cc', 'carga')
    list_filter = ('carga__obra', 'origen')
    search_fields = ('corr', 'proveedor', 'documento', 'oc', 'cc')
    list_select_related = ('carga__obra',)


@admin.register(LineaOC)
class LineaOCAdmin(SoloLectura, admin.ModelAdmin):
    list_display = ('oc', 'linea_oc', 'proveedor', 'glosa', 'estado_linea', 'monto_por_recibir', 'cc', 'carga')
    list_filter = ('carga__obra',)
    search_fields = ('oc', 'proveedor', 'glosa', 'cc')
    list_select_related = ('carga__obra',)


@admin.register(LineaSC)
class LineaSCAdmin(SoloLectura, admin.ModelAdmin):
    list_display = ('nro_sc', 'n_linea', 'subcontratista', 'actividad', 'estado', 'saldo_pesos', 'cc', 'carga')
    list_filter = ('carga__obra',)
    search_fields = ('nro_sc', 'subcontratista', 'cc')
    list_select_related = ('carga__obra',)

"""Admin de solo lectura: las proyecciones se editan en la ficha de cuenta (y por ahora con las funciones de
proyecciones/servicios.py); los cierres y comentarios, con sus acciones de Novus."""
from django.contrib import admin

from cargas.admin import SoloLectura

from .models import CambioProyeccion, Cierre, CierreCuenta, Comentario, LineaProyeccion, Proyeccion, VersionComentario


class LineaInline(SoloLectura, admin.TabularInline):
    model = LineaProyeccion
    fields = ('orden', 'seccion', 'descripcion', 'unidad', 'cantidad', 'precio_unitario', 'origen')
    extra = 0


class CambioInline(SoloLectura, admin.TabularInline):
    model = CambioProyeccion
    fields = ('fecha', 'usuario', 'rol', 'origen', 'total_anterior', 'total_nuevo', 'motivo')
    extra = 0


@admin.register(Proyeccion)
class ProyeccionAdmin(SoloLectura, admin.ModelAdmin):
    list_display = ('cuenta', 'total', 'monto_directo', 'version', 'actualizada_por', 'actualizada_en')
    list_filter = ('cuenta__obra',)
    search_fields = ('cuenta__cc', 'cuenta__nombre')
    inlines = [LineaInline, CambioInline]


class CierreCuentaInline(SoloLectura, admin.TabularInline):
    model = CierreCuenta
    fields = ('cc', 'presupuesto', 'comprometido', 'gastado', 'proyeccion', 'dinero_para_comprar', 'resultado')
    extra = 0


@admin.register(Cierre)
class CierreAdmin(SoloLectura, admin.ModelAdmin):
    list_display = ('obra', 'periodo', 'historico', 'estado', 'cerrado_por', 'cerrado_en')
    list_filter = ('obra', 'historico', 'estado')
    inlines = [CierreCuentaInline]


class VersionInline(SoloLectura, admin.TabularInline):
    model = VersionComentario
    fields = ('editado_en', 'editado_por', 'texto')
    extra = 0


@admin.register(Comentario)
class ComentarioAdmin(SoloLectura, admin.ModelAdmin):
    list_display = ('cuenta', 'creado_en', 'autor', 'texto', 'editado_en', 'borrado')
    list_filter = ('obra', 'borrado')
    search_fields = ('texto', 'cuenta__cc')
    inlines = [VersionInline]

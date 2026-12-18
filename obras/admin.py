from django.contrib import admin

from .models import Cuenta, Empresa, Obra


@admin.register(Empresa)
class EmpresaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'codigo', 'activa', 'muestra_utilidad')
    search_fields = ('nombre', 'codigo')


@admin.register(Obra)
class ObraAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre', 'empresa', 'sistema_origen', 'estado')
    list_filter = ('empresa', 'sistema_origen', 'estado')
    search_fields = ('codigo', 'nombre')


@admin.register(Cuenta)
class CuentaAdmin(admin.ModelAdmin):
    list_display = ('cc', 'nombre', 'familia', 'obra', 'activa')
    list_filter = ('obra', 'activa')
    search_fields = ('cc', 'nombre')

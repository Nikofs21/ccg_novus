from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet

from .models import MembresiaObra, Permiso, RegistroIngreso, Rol, UsoDiario, Usuario, validar_obras


class MembresiaFormSet(BaseInlineFormSet):
    """Valida las obras activas del usuario considerando todas las filas del formulario a la vez
    (dos obras agregadas en el mismo guardado también cuentan)."""

    def clean(self):
        super().clean()
        usuario = self.instance
        obras = []
        for f in self.forms:
            if not hasattr(f, 'cleaned_data') or f.cleaned_data.get('DELETE') or not f.cleaned_data.get('obra'):
                continue
            if f.cleaned_data.get('activa'):
                obras.append(f.cleaned_data['obra'])
        if not obras:
            return
        if usuario.es_novus:
            raise ValidationError('Los usuarios Novus no necesitan obras: tienen acceso a todas.')
        if not usuario.rol_id:
            raise ValidationError('Asigna un rol al usuario antes de darle obras.')
        validar_obras(usuario.rol, obras)


class MembresiaInline(admin.TabularInline):
    model = MembresiaObra
    formset = MembresiaFormSet
    fk_name = 'usuario'
    extra = 0
    verbose_name = 'Obra con acceso'
    verbose_name_plural = 'Obras con acceso'
    fields = ('obra', 'activa', 'desde', 'hasta')


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    ordering = ('email',)
    list_display = ('email', 'nombre', 'apellido', 'rol_visible', 'is_active', 'last_login')
    list_filter = ('es_novus', 'rol', 'is_active')
    search_fields = ('email', 'nombre', 'apellido')
    inlines = [MembresiaInline]
    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Datos', {'fields': ('nombre', 'apellido')}),
        ('Rol', {'fields': ('es_novus', 'rol', 'cargo')}),
        ('Acceso', {'fields': ('is_active', 'is_staff', 'is_superuser')}),
        ('Fechas', {'fields': ('last_login',)}),
    )
    add_fieldsets = ((None, {'classes': ('wide',), 'fields': ('email', 'nombre', 'apellido', 'es_novus', 'rol',
                                                                'cargo', 'password1', 'password2')}),)
    readonly_fields = ('last_login',)

    @admin.display(description='Rol')
    def rol_visible(self, obj):
        return obj.rol_visible


@admin.register(Rol)
class RolAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'codigo', 'varias_obras', 'permite_cargo')
    filter_horizontal = ('permisos',)


@admin.register(Permiso)
class PermisoAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre')


@admin.register(MembresiaObra)
class MembresiaObraAdmin(admin.ModelAdmin):
    list_display = ('usuario', 'obra', 'rol_del_usuario', 'activa', 'desde', 'hasta')
    list_filter = ('activa', 'usuario__rol', 'obra__empresa', 'obra')

    @admin.display(description='Rol')
    def rol_del_usuario(self, obj):
        return obj.usuario.rol_visible
    search_fields = ('usuario__email', 'usuario__nombre', 'usuario__apellido', 'obra__nombre')


@admin.register(RegistroIngreso)
class RegistroIngresoAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'email', 'usuario', 'exitoso', 'motivo', 'ip')
    list_filter = ('exitoso',)
    search_fields = ('email',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(UsoDiario)
class UsoDiarioAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'usuario', 'obra', 'primera_visita', 'ultima_visita', 'paginas', 'fichas_cuenta')
    list_filter = ('obra',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

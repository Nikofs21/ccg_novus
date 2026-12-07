from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models


class UsuarioManager(BaseUserManager):
    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError('El email es obligatorio')
        usuario = self.model(email=self.normalize_email(email).lower(), **extra)
        usuario.set_password(password)
        usuario.save(using=self._db)
        return usuario

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault('is_staff', True)
        extra.setdefault('is_superuser', True)
        extra.setdefault('es_novus', True)
        return self.create_user(email, password, **extra)


class Usuario(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)
    nombre = models.CharField(max_length=150)
    apellido = models.CharField(max_length=150)
    es_novus = models.BooleanField(
        'Novus', default=False,
        help_text='Acceso total a todas las empresas y obras, siempre. Solo personal de Novus.')
    rol = models.ForeignKey(
        'Rol', null=True, blank=True, on_delete=models.PROTECT, related_name='usuarios',
        help_text='Un solo rol por usuario. Los usuarios Novus no llevan rol (tienen acceso a todo).')
    cargo = models.CharField(
        max_length=120, blank=True,
        help_text='Solo para roles que lo permiten (Gerencia). Ej. Gerente de proyectos. Se muestra en lugar del rol.')
    is_active = models.BooleanField('activo', default=True)
    is_staff = models.BooleanField('acceso al panel de Django', default=False)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    objects = UsuarioManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['nombre', 'apellido']

    class Meta:
        verbose_name = 'Usuario'
        verbose_name_plural = 'Usuarios'

    def __str__(self):
        return f'{self.get_full_name()} ({self.email})'

    def get_full_name(self):
        return f'{self.nombre} {self.apellido}'.strip()

    def get_short_name(self):
        return self.nombre

    @property
    def rol_visible(self):
        """Lo que se muestra junto al nombre: el cargo si tiene, si no el rol; Novus para Novus."""
        if self.es_novus:
            return 'Novus'
        return self.cargo or (self.rol.nombre if self.rol_id else 'Sin rol')

    def clean(self):
        super().clean()
        if self.es_novus and self.rol_id:
            raise ValidationError({'rol': 'Los usuarios Novus no llevan rol: ya tienen acceso a todo.'})
        if self.cargo and not (self.rol_id and self.rol.permite_cargo):
            raise ValidationError({'cargo': 'Solo los roles que lo permiten (Gerencia) llevan cargo.'})
        if self.pk and self.rol_id:
            activas = list(self.membresias.filter(activa=True).select_related('obra'))
            validar_obras(self.rol, [m.obra for m in activas])


def validar_obras(rol, obras):
    """Reglas de obras activas según el rol: un rol de obra, una sola obra; un rol con varias obras, todas de una
    misma empresa."""
    obras = [o for o in obras if o is not None]
    if not rol.varias_obras and len(obras) > 1:
        raise ValidationError(f'El rol {rol} permite una sola obra activa; tiene: {", ".join(map(str, obras))}.')
    if rol.varias_obras and len({o.empresa_id for o in obras}) > 1:
        raise ValidationError(f'El rol {rol} puede tener varias obras, pero todas de una misma empresa.')


class Permiso(models.Model):
    """Espejo en base de datos del catálogo `acceso.permisos.PERMISOS` (lo sincroniza `crear_roles`)."""
    codigo = models.CharField(max_length=80, unique=True)
    nombre = models.CharField(max_length=180)

    class Meta:
        ordering = ['codigo']
        verbose_name = 'Permiso'
        verbose_name_plural = 'Permisos'

    def __str__(self):
        return self.nombre


class Rol(models.Model):
    codigo = models.CharField(max_length=80, unique=True)
    nombre = models.CharField(max_length=120)
    varias_obras = models.BooleanField(
        default=False, help_text='Puede tener membresía activa en varias obras de su empresa (ej. Gerencia).')
    permite_cargo = models.BooleanField(
        default=False, help_text='Sus usuarios pueden tener un cargo que se muestra en lugar del rol (ej. Gerencia).')
    permisos = models.ManyToManyField(Permiso, blank=True, related_name='roles')

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Rol'
        verbose_name_plural = 'Roles'

    def __str__(self):
        return self.nombre


class MembresiaObra(models.Model):
    """Obras a las que tiene acceso un usuario cliente. El rol es del usuario (uno solo), no de la membresía."""
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='membresias')
    obra = models.ForeignKey('obras.Obra', on_delete=models.CASCADE, related_name='membresias')
    activa = models.BooleanField(default=True)
    otorgada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name='membresias_otorgadas')
    desde = models.DateField(null=True, blank=True)
    hasta = models.DateField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Membresía de obra'
        verbose_name_plural = 'Membresías de obra'
        constraints = [models.UniqueConstraint(fields=['usuario', 'obra'], name='membresia_unica_usuario_obra')]

    def __str__(self):
        return f'{self.usuario} - {self.obra}'

    def clean(self):
        if not self.usuario_id or not self.obra_id:
            return
        if self.usuario.es_novus:
            raise ValidationError('Los usuarios Novus no necesitan membresías: tienen acceso a todas las obras.')
        if not self.usuario.rol_id:
            raise ValidationError('Asigna primero un rol al usuario.')
        if self.activa:
            otras = [m.obra for m in MembresiaObra.objects.filter(usuario_id=self.usuario_id, activa=True)
                     .exclude(pk=self.pk).select_related('obra')]
            validar_obras(self.usuario.rol, otras + [self.obra])


class RegistroIngreso(models.Model):
    """Cada inicio de sesión y cada intento fallido (respaldo de quién entra a la plataforma)."""
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name='ingresos')
    email = models.EmailField(blank=True, help_text='Correo usado (también en intentos fallidos)')
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    exitoso = models.BooleanField(default=True)
    motivo = models.CharField(max_length=180, blank=True, help_text='Motivo del fallo, si lo hubo')
    ip = models.GenericIPAddressField(null=True, blank=True)
    navegador = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'Registro de ingreso'
        verbose_name_plural = 'Registros de ingreso'

    def __str__(self):
        return f'{self.email} {self.fecha:%d-%m-%Y %H:%M} {"ok" if self.exitoso else "fallido"}'


class UsoDiario(models.Model):
    """Una fila por usuario, obra y día: cuánto usó la plataforma (no se guarda cada clic)."""
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='uso_diario')
    obra = models.ForeignKey('obras.Obra', null=True, blank=True, on_delete=models.CASCADE, related_name='uso_diario')
    fecha = models.DateField(db_index=True)
    primera_visita = models.DateTimeField()
    ultima_visita = models.DateTimeField()
    paginas = models.PositiveIntegerField(default=0)
    fichas_cuenta = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'Uso diario'
        verbose_name_plural = 'Uso diario'
        constraints = [models.UniqueConstraint(fields=['usuario', 'obra', 'fecha'], name='uso_unico_usuario_obra_dia')]

    def __str__(self):
        return f'{self.usuario} {self.obra} {self.fecha}'

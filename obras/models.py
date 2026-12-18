from django.db import models


class Empresa(models.Model):
    nombre = models.CharField(max_length=180)
    codigo = models.CharField(max_length=30, unique=True)
    activa = models.BooleanField(default=True)
    muestra_utilidad = models.BooleanField(
        'muestra la utilidad de la empresa', default=True,
        help_text='En obras con contrato en UF, muestra la "Utilidad <empresa>" (lo que cobra la empresa − proyección) en '
                  'los gráficos. Sin contrato en UF no aparece aunque esté activa.')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Empresa'
        verbose_name_plural = 'Empresas'

    def __str__(self):
        return self.nombre


class Obra(models.Model):
    class SistemaOrigen(models.TextChoices):
        ICONSTRUYE = 'iConstruye', 'iConstruye'
        SAP = 'SAP', 'SAP'

    class Estado(models.TextChoices):
        ACTIVA = 'activa', 'Activa'
        TERMINADA = 'terminada', 'Terminada'

    empresa = models.ForeignKey(Empresa, on_delete=models.PROTECT, related_name='obras')
    codigo = models.CharField(max_length=30, help_text='Ej. 371')
    nombre = models.CharField(max_length=180)
    sistema_origen = models.CharField(max_length=20, choices=SistemaOrigen.choices)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.ACTIVA)
    fecha_inicio = models.DateField(null=True, blank=True)
    fecha_termino_contractual = models.DateField(null=True, blank=True)
    fecha_termino_estimada = models.DateField(
        null=True, blank=True,
        help_text='Término aproximado vigente (Novus lo actualiza si la obra se atrasa). Define los meses que se muestran; '
                  'la obra puede pasarse de esta fecha sin que se bloquee nada.')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['empresa__nombre', 'codigo']
        verbose_name = 'Obra'
        verbose_name_plural = 'Obras'
        constraints = [models.UniqueConstraint(fields=['empresa', 'codigo'], name='obra_codigo_unico_por_empresa')]

    def __str__(self):
        return f'{self.codigo} {self.nombre}'


class Cuenta(models.Model):
    """Catálogo estable de cuentas de costo de una obra. Las cargas lo actualizan (agregan cuentas nuevas y
    actualizan nombres); a él se cuelgan proyecciones, comentarios y cierres."""
    obra = models.ForeignKey(Obra, on_delete=models.CASCADE, related_name='cuentas')
    cc = models.CharField('cuenta', max_length=40)
    nombre = models.CharField(max_length=255)
    familia = models.CharField(max_length=255, blank=True)
    orden = models.PositiveIntegerField(default=0, help_text='Fila de la cuenta en la hoja CCG (orden de exportación)')
    activa = models.BooleanField(default=True)

    class Meta:
        ordering = ['obra', 'orden', 'cc']
        verbose_name = 'Cuenta de costo'
        verbose_name_plural = 'Cuentas de costo'
        constraints = [models.UniqueConstraint(fields=['obra', 'cc'], name='cuenta_unica_por_obra')]

    def __str__(self):
        return f'{self.cc} {self.nombre}'

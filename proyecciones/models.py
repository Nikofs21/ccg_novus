"""Proyecciones (viven en la web desde la carga inicial), su historial, cierres de período y comentarios.

Una proyección por cuenta: si su hojita tiene líneas, la proyección es la suma de las líneas; si no, es el monto directo.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

from obras.models import Cuenta, Obra


class Proyeccion(models.Model):
    cuenta = models.OneToOneField(Cuenta, on_delete=models.CASCADE, related_name='proyeccion')
    monto_directo = models.FloatField(default=0)
    formula_monto = models.TextField(blank=True, default='', help_text='Cálculo con que se escribió el monto directo (ej. =1500000+2300000)')
    total = models.FloatField(default=0, help_text='Suma de las líneas si hay; si no, el monto directo (guardado para consultas)')
    version = models.PositiveIntegerField(default=0, help_text='Sube con cada guardado; detecta ediciones simultáneas')
    actualizada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    actualizada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Proyección'
        verbose_name_plural = 'Proyecciones'

    def __str__(self):
        return f'{self.cuenta} · {self.total:,.0f}'


class LineaProyeccion(models.Model):
    proyeccion = models.ForeignKey(Proyeccion, on_delete=models.CASCADE, related_name='lineas')
    orden = models.PositiveIntegerField(default=0)
    seccion = models.TextField(blank=True, default='')
    descripcion = models.TextField(blank=True, default='')
    unidad = models.CharField(max_length=30, blank=True, default='')
    cantidad = models.FloatField(default=0)
    precio_unitario = models.FloatField(default=0)
    formula_cantidad = models.TextField(blank=True, default='', help_text='Cálculo con que se escribió la cantidad (ej. =2351-491)')
    formula_precio = models.TextField(blank=True, default='', help_text='Cálculo con que se escribió el precio (ej. =2,24*41000)')
    origen = models.TextField(blank=True, default='', help_text='De dónde vino la línea en la carga inicial (ej. "hoja M.03.02.01")')

    class Meta:
        ordering = ['proyeccion', 'orden', 'id']
        verbose_name = 'Línea de proyección'
        verbose_name_plural = 'Líneas de proyección'

    @property
    def total(self):
        return self.cantidad * self.precio_unitario


class CambioProyeccion(models.Model):
    class Origen(models.TextChoices):
        EN_REUNION = 'en_reunion', 'En reunión'
        ENTRE_REUNIONES = 'entre_reuniones', 'Entre reuniones'
        CARGA_INICIAL = 'carga_inicial', 'Carga inicial'

    proyeccion = models.ForeignKey(Proyeccion, on_delete=models.CASCADE, related_name='cambios')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    rol = models.CharField(max_length=120, blank=True, help_text='Rol o cargo del usuario al momento del cambio')
    fecha = models.DateTimeField(auto_now_add=True)
    origen = models.CharField(max_length=20, choices=Origen.choices)
    total_anterior = models.FloatField(default=0)
    total_nuevo = models.FloatField(default=0)
    monto_directo_anterior = models.FloatField(default=0)
    monto_directo_nuevo = models.FloatField(default=0)
    formula_monto_anterior = models.TextField(blank=True, default='')
    formula_monto_nuevo = models.TextField(blank=True, default='')
    lineas_antes = models.JSONField(default=list)
    lineas_despues = models.JSONField(default=list)
    motivo = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-fecha', '-id']
        verbose_name = 'Cambio de proyección'
        verbose_name_plural = 'Historial de proyecciones'


class Cierre(models.Model):
    """Foto mensual de la obra (una por obra y mes). Los cierres históricos vienen de la carga inicial (columnas de
    proyección por mes del CCG) y solo tienen la proyección; los de la web guardan todos los indicadores."""
    class Estado(models.TextChoices):
        VIGENTE = 'vigente', 'Vigente'
        ANULADO = 'anulado', 'Anulado'

    obra = models.ForeignKey(Obra, on_delete=models.CASCADE, related_name='cierres')
    periodo = models.DateField(help_text='Primer día del mes cerrado')
    historico = models.BooleanField(default=False, help_text='Viene de la carga inicial: solo proyecciones')
    carga = models.ForeignKey('cargas.Carga', null=True, blank=True, on_delete=models.SET_NULL, related_name='cierres',
                              help_text='Carga publicada al momento de cerrar (vacía en los históricos)')
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.VIGENTE)
    cerrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    cerrado_en = models.DateTimeField(auto_now_add=True)
    anulado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    anulado_en = models.DateTimeField(null=True, blank=True)
    motivo_anulacion = models.TextField(blank=True, default='')
    # resultado de la obra a ese mes (en los históricos de LN, tal como estaba en la hoja RESUMEN)
    venta = models.FloatField(null=True, blank=True)
    proyeccion_total = models.FloatField(null=True, blank=True)
    resultado = models.FloatField(null=True, blank=True, help_text='Venta − proyección')
    imprevistos = models.FloatField(null=True, blank=True, help_text='Imprevistos disponibles')
    conceptos = models.JSONField(default=list, blank=True, help_text='Otros conceptos del resultado: [{nombre, formula, monto}]')
    resultado_final = models.FloatField(null=True, blank=True)
    utilidad_empresa = models.FloatField(
        null=True, blank=True,
        help_text='Obras en UF (BEFCO): UF del contrato + adicionales × UF promedio (FACT!H4) − proyección. Vacía en los históricos')

    class Meta:
        ordering = ['obra', '-periodo']
        verbose_name = 'Cierre de período'
        verbose_name_plural = 'Cierres de período'
        constraints = [models.UniqueConstraint(fields=['obra', 'periodo'], condition=Q(estado='vigente'),
                                               name='un_cierre_vigente_por_obra_y_mes')]

    def __str__(self):
        return f'{self.obra} · {self.periodo:%m-%Y}{" (histórico)" if self.historico else ""}'


def _indicador():
    return models.FloatField(null=True, blank=True)


class CierreCuenta(models.Model):
    cierre = models.ForeignKey(Cierre, on_delete=models.CASCADE, related_name='cuentas')
    cuenta = models.ForeignKey(Cuenta, null=True, on_delete=models.SET_NULL, related_name='+')
    cc = models.CharField('cuenta', max_length=40)
    # los 13 indicadores de calculo.CAMPOS (vacíos en los cierres históricos, salvo proyección)
    presupuesto = _indicador()
    reajuste = _indicador()
    adicionales = _indicador()
    ejecutado = _indicador()
    sub_x_ejecutar = _indicador()
    oc_x_recibir = _indicador()
    comprometido = _indicador()
    stock = _indicador()
    gastado = _indicador()
    ganado = _indicador()
    proyeccion = _indicador()
    dinero_para_comprar = _indicador()
    resultado = _indicador()
    monto_directo = _indicador()
    lineas = models.JSONField(default=list, help_text='Copia de las líneas de proyección al cerrar')

    class Meta:
        ordering = ['cierre', 'id']
        verbose_name = 'Cuenta del cierre'
        verbose_name_plural = 'Cuentas del cierre'
        indexes = [models.Index(fields=['cierre', 'cc'], name='proy_cierrecuenta_cc')]


class Comentario(models.Model):
    """Acta por cuenta, o de la obra completa para un mes (cuenta vacía y periodo): lista con fecha que crece. Solo Novus
    escribe, edita o borra; borrar lo oculta y cada edición guarda la versión anterior (historial a mano, no visible por
    defecto)."""
    obra = models.ForeignKey(Obra, on_delete=models.CASCADE, related_name='comentarios')
    cuenta = models.ForeignKey(Cuenta, null=True, blank=True, on_delete=models.CASCADE, related_name='comentarios')
    periodo = models.DateField(null=True, blank=True, help_text='Mes, en los comentarios de obra')
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    creado_en = models.DateTimeField(auto_now_add=True)
    texto = models.TextField()
    editado_en = models.DateTimeField(null=True, blank=True)
    borrado = models.BooleanField(default=False)
    borrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    borrado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['cuenta', '-creado_en']
        verbose_name = 'Comentario'
        verbose_name_plural = 'Comentarios'


class VersionComentario(models.Model):
    comentario = models.ForeignKey(Comentario, on_delete=models.CASCADE, related_name='versiones')
    texto = models.TextField(help_text='Texto antes de la edición')
    editado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    editado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['comentario', '-editado_en']
        verbose_name = 'Versión anterior de comentario'
        verbose_name_plural = 'Versiones anteriores de comentarios'


class ConceptoResultado(models.Model):
    """Otro concepto del resultado final de la obra (reajuste de contrato, estimación de reajuste, provisiones…). Vive en
    la web, lo edita Novus; el monto puede escribirse como cálculo (=1500000000*0.02), igual que en el Excel."""
    obra = models.ForeignKey(Obra, on_delete=models.CASCADE, related_name='conceptos_resultado')
    nombre = models.CharField(max_length=200)
    formula = models.TextField(blank=True, default='', help_text='Monto o cálculo; ej. 412499195 o =1500000000*0.02')
    monto = models.FloatField(default=0)
    orden = models.PositiveIntegerField(default=0)
    activo = models.BooleanField(default=True)
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    actualizado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['obra', 'orden', 'id']
        verbose_name = 'Concepto del resultado'
        verbose_name_plural = 'Conceptos del resultado'

    def __str__(self):
        return f'{self.nombre}: {self.monto:,.0f}'


class CambioConcepto(models.Model):
    concepto = models.ForeignKey(ConceptoResultado, on_delete=models.CASCADE, related_name='cambios')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    fecha = models.DateTimeField(auto_now_add=True)
    nombre = models.CharField(max_length=200)
    formula_anterior = models.TextField(blank=True, default='')
    monto_anterior = models.FloatField(null=True, blank=True)
    formula_nueva = models.TextField(blank=True, default='')
    monto_nuevo = models.FloatField(null=True, blank=True)
    motivo = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-fecha', '-id']
        verbose_name = 'Cambio de concepto del resultado'
        verbose_name_plural = 'Historial de conceptos del resultado'

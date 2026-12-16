"""Cargas: cada carga es una foto completa de una obra a una fecha de corte, tal como viene en el archivo de carga
(formato v1, docs/formato-carga-v1.md). Los nombres de los campos son los mismos de las columnas del archivo, así el
importador y la exportación no necesitan tablas de equivalencia.

Montos en FloatField (no Decimal) a propósito: el CCG calcula en punto flotante y la web debe dar exactamente lo mismo.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

from obras.models import Obra


def _texto():
    return models.TextField(blank=True, default='')


def _numero():
    return models.FloatField(null=True, blank=True)


def _fecha():
    return models.DateField(null=True, blank=True)


def _entero():
    return models.IntegerField(null=True, blank=True)


def _cuenta():
    return models.CharField('cuenta', max_length=40, blank=True, default='')


class Carga(models.Model):
    class Estado(models.TextChoices):
        BORRADOR = 'borrador', 'Borrador'
        PUBLICADA = 'publicada', 'Publicada'
        REEMPLAZADA = 'reemplazada', 'Reemplazada'
        ANULADA = 'anulada', 'Anulada'

    obra = models.ForeignKey(Obra, on_delete=models.PROTECT, related_name='cargas')
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.BORRADOR)
    nombre_archivo = models.CharField(max_length=255, blank=True)
    comparada_con = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
        help_text='Carga publicada contra la que se compararon los gastos al subir. Si al publicar ya no es la publicada, '
                  'hay que volver a subir el archivo.')
    pendiente_confirmar_eliminaciones = models.BooleanField(
        default=False, help_text='Faltan gastos que estaban publicados; Novus debe confirmar que se eliminaron a propósito.')

    # hoja "obra"
    version_formato = models.CharField(max_length=10)
    fecha_corte = models.DateField()
    mes_cerrado = _fecha()
    primer_mes = _fecha()
    sistema_origen = models.CharField(max_length=20, blank=True)
    uf_contrato = _numero()
    contrato_uf = _numero()
    adicionales_uf = _numero()
    otros_uf = _numero()
    uf_por_facturar = _numero()
    fecha_uf_por_facturar = _fecha()
    uf_ponderada_ccg = _numero()
    reajuste_metodo = models.CharField(max_length=30, blank=True)
    uf_base_reajuste = _numero()
    reajuste_divisor = _numero()
    reajuste_factor = _numero()
    reajuste_formula = _texto()
    hoja_presupuesto = models.CharField(max_length=60, blank=True)
    # regla del ganado de cada mes (fila "ganado" de la hoja CCG): 'ep' (estados de pago, BEFCO) o 'produccion'
    # (columna mensual del APU/BASE, LN). Vacío en cargas antiguas: avance de la partida × presupuesto.
    ganado_mensual = models.CharField(max_length=20, blank=True)

    subida_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    subida_en = models.DateTimeField(auto_now_add=True)
    publicada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    publicada_en = models.DateTimeField(null=True, blank=True)
    anulada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    anulada_en = models.DateTimeField(null=True, blank=True)
    motivo_anulacion = _texto()

    class Meta:
        ordering = ['obra', '-fecha_corte', '-subida_en']
        verbose_name = 'Carga'
        verbose_name_plural = 'Cargas'
        constraints = [
            models.UniqueConstraint(fields=['obra'], condition=Q(estado='publicada'), name='una_carga_publicada_por_obra'),
        ]

    def __str__(self):
        return f'{self.obra} · {self.fecha_corte:%d-%m-%Y} · {self.get_estado_display()}'


class DetalleCarga(models.Model):
    """Base de las tablas de detalle. HOJA = nombre de la hoja en el archivo; REQUERIDAS = columnas sin las cuales la
    hoja no se puede cargar (las demás pueden faltar y quedan vacías)."""
    HOJA = None
    REQUERIDAS = ()
    carga = models.ForeignKey(Carga, on_delete=models.CASCADE, related_name='%(class)s_set')

    class Meta:
        abstract = True


class CuentaCarga(DetalleCarga):
    HOJA = 'cuentas'
    REQUERIDAS = ('cc', 'nombre')
    cc = _cuenta()
    nombre = _texto()
    familia = _texto()
    orden = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = 'Cuenta de la carga'
        verbose_name_plural = 'Cuentas de la carga'
        indexes = [models.Index(fields=['carga', 'cc'], name='cargas_cuenta_carga_cc')]


class PartidaPresupuesto(DetalleCarga):
    HOJA = 'presupuesto'
    REQUERIDAS = ('presupuesto', 'cc')
    fila_base = _entero()
    corr_partida = models.CharField(max_length=40, blank=True, default='')
    codigo = _texto()
    descripcion = _texto()
    unidad = _texto()
    cantidad = _numero()
    precio_unitario = _numero()
    presupuesto = _numero()
    presupuesto_uf = _numero()
    ganado = _numero()
    cc = _cuenta()
    # agrupación de la tabla de partidas de la hojita (opcionales; el BASE de BEFCO y LN las tiene). La cantidad y unidad
    # de la partida no son las del insumo: 968 m3 de muro llevan 1.016,4 m3 de hormigón.
    etapa = _texto()
    subetapa = _texto()
    partida = _texto()
    unidad_partida = _texto()
    cantidad_partida = _numero()

    class Meta:
        verbose_name = 'Partida de presupuesto'
        verbose_name_plural = 'Partidas de presupuesto'
        indexes = [models.Index(fields=['carga', 'cc'], name='cargas_partida_carga_cc')]


class AvancePartida(DetalleCarga):
    HOJA = 'avance'
    REQUERIDAS = ('corr_partida', 'periodo')
    corr_partida = models.CharField(max_length=40, blank=True, default='')
    fila_base = _entero()
    periodo = _fecha()
    avance_acumulado = _numero()
    ganado_mes = _numero()  # monto ganado de la partida en el mes (columna mensual del APU/BASE, regla 'produccion')

    class Meta:
        verbose_name = 'Avance de partida'
        verbose_name_plural = 'Avances de partida'


class EpObra(DetalleCarga):
    HOJA = 'ep_obra'
    REQUERIDAS = ('neto_uf', 'neto_pesos')
    seccion = _texto()
    n_factura = _texto()
    concepto = _texto()
    fecha = _fecha()
    uf_ep = _numero()
    avance_uf = _numero()
    neto_uf = _numero()
    neto_pesos = _numero()
    periodo = _fecha()
    # avance, utilidad y gastos generales en pesos (FACT L, O, P): su suma es el ganado del mes (regla 'ep')
    avance_pesos = _numero()
    utilidad_pesos = _numero()
    gg_pesos = _numero()

    class Meta:
        verbose_name = 'Estado de pago de la obra'
        verbose_name_plural = 'Estados de pago de la obra'


class Adicional(DetalleCarga):
    HOJA = 'adicionales'
    REQUERIDAS = ('cc', 'monto_pesos')
    origen = _texto()
    fila = _entero()
    n_adicional = _texto()
    descripcion = _texto()
    cc = _cuenta()
    monto_pesos = _numero()
    monto_uf = _numero()
    uf = _numero()
    ganado = _numero()
    nota = _texto()

    class Meta:
        verbose_name = 'Adicional'
        verbose_name_plural = 'Adicionales'
        indexes = [models.Index(fields=['carga', 'cc'], name='cargas_adicional_carga_cc')]


class Gasto(DetalleCarga):
    HOJA = 'gastos'
    REQUERIDAS = ('corr', 'monto', 'periodo', 'cc')
    fila_ccg = _entero()
    corr = models.CharField(max_length=40, blank=True, default='')
    comp = _texto()
    fecha_emision = _fecha()
    documento = _texto()
    codigo = _texto()
    articulo = _texto()
    glosa = _texto()
    unidad = _texto()
    cantidad = _numero()
    rut = _texto()
    proveedor = _texto()
    oc = _texto()
    factura = _texto()
    origen = _texto()
    monto = _numero()
    periodo = _fecha()
    cc = _cuenta()

    class Meta:
        verbose_name = 'Gasto'
        verbose_name_plural = 'Gastos'
        indexes = [models.Index(fields=['carga', 'cc'], name='cargas_gasto_carga_cc'),
                   models.Index(fields=['carga', 'corr'], name='cargas_gasto_carga_corr')]


class LineaOC(DetalleCarga):
    HOJA = 'oc_lineas'
    REQUERIDAS = ('oc', 'monto_por_recibir', 'cc')
    fila_ccg = _entero()
    oc = _texto()
    linea_oc = _texto()
    nombre_oc = _texto()
    fecha = _fecha()
    rut = _texto()
    proveedor = _texto()
    codigo = _texto()
    articulo = _texto()
    glosa = _texto()
    cc_iconstruye = _texto()
    estado_linea = _texto()
    unidad = _texto()
    moneda = _texto()
    cantidad_oc = _numero()
    cantidad_recibida = _numero()
    precio_unitario = _numero()
    monto_oc = _numero()
    monto_recibido = _numero()
    estado_oc = _texto()
    precio_unitario_origen = _numero()
    monto_por_recibir = _numero()
    cc = _cuenta()
    revisar_pu = _texto()
    clave_linea = _texto()

    class Meta:
        verbose_name = 'Línea de OC'
        verbose_name_plural = 'Líneas de OC'
        indexes = [models.Index(fields=['carga', 'cc'], name='cargas_lineaoc_carga_cc')]


class LineaSC(DetalleCarga):
    HOJA = 'sc_lineas'
    REQUERIDAS = ('nro_sc', 'saldo_pesos', 'cc')
    fila_ccg = _entero()
    nro_sc = _texto()
    n_linea = _texto()
    tipo = _texto()
    rut = _texto()
    subcontratista = _texto()
    actividad = _texto()
    glosa = _texto()
    cc_iconstruye = _texto()
    unidad = _texto()
    moneda = _texto()
    monto_pesos = _numero()
    avance_pesos = _numero()
    estado = _texto()
    saldo_pesos = _numero()
    cc = _cuenta()

    class Meta:
        verbose_name = 'Línea de SC'
        verbose_name_plural = 'Líneas de SC'
        indexes = [models.Index(fields=['carga', 'cc'], name='cargas_lineasc_carga_cc')]


class Inventario(DetalleCarga):
    HOJA = 'inventario'
    REQUERIDAS = ('stock_valorizado', 'cc')
    fila_ccg = _entero()
    bodega = _texto()
    codigo = _texto()
    articulo = _texto()
    unidad = _texto()
    stock_valorizado = _numero()
    cc = _cuenta()

    class Meta:
        verbose_name = 'Línea de inventario'
        verbose_name_plural = 'Inventario'
        indexes = [models.Index(fields=['carga', 'cc'], name='cargas_inventario_carga_cc')]


class Ajuste(DetalleCarga):
    HOJA = 'ajustes'
    REQUERIDAS = ('cc', 'campo', 'monto')
    cc = _cuenta()
    campo = models.CharField(max_length=30, blank=True, default='')
    periodo = _fecha()
    monto = _numero()
    motivo = _texto()
    evidencia = _texto()

    class Meta:
        verbose_name = 'Ajuste'
        verbose_name_plural = 'Ajustes'


# Hojas de detalle en el orden del archivo
MODELOS_DETALLE = [CuentaCarga, PartidaPresupuesto, AvancePartida, EpObra, Adicional, Gasto, LineaOC, LineaSC, Inventario, Ajuste]


class Validacion(models.Model):
    class Nivel(models.TextChoices):
        BLOQUEA = 'bloquea', 'Bloquea'
        CONFIRMAR = 'confirmar', 'Requiere confirmación'
        AVISO = 'aviso', 'Aviso'
        INFO = 'info', 'Info'

    class Origen(models.TextChoices):
        WEB = 'web', 'Revisión de la web'
        GENERADOR = 'generador', 'Generador del archivo'

    carga = models.ForeignKey(Carga, on_delete=models.CASCADE, related_name='validaciones')
    origen = models.CharField(max_length=20, choices=Origen.choices, default=Origen.WEB)
    nivel = models.CharField(max_length=20, choices=Nivel.choices)
    hoja = models.CharField(max_length=40, blank=True)
    detalle = models.TextField()

    class Meta:
        ordering = ['carga', 'origen', 'id']
        verbose_name = 'Validación'
        verbose_name_plural = 'Validaciones'

    def __str__(self):
        return f'{self.nivel} · {self.hoja} · {self.detalle[:80]}'


class CambioGasto(models.Model):
    """Un campo de un gasto que cambió respecto de la carga publicada al momento de subir (mismo correlativo).
    Se guarda siempre: permite mostrar en pantalla qué cambió y en qué carga.
    Los cambios solo de cuenta no cuentan para el umbral de "base distinta", pero quedan pendientes de revisión."""
    carga = models.ForeignKey(Carga, on_delete=models.CASCADE, related_name='cambios_gasto')
    corr = models.CharField(max_length=40)
    campo = models.CharField(max_length=30)
    antes = _texto()
    despues = _texto()
    pendiente_revision = models.BooleanField(default=False)
    revisado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    revisado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['carga', 'corr', 'campo']
        verbose_name = 'Cambio de gasto'
        verbose_name_plural = 'Cambios de gastos'
        indexes = [models.Index(fields=['carga', 'corr'], name='cargas_cambio_carga_corr')]


class EliminacionGasto(models.Model):
    """Gasto que estaba en la carga publicada y no viene en la nueva. La carga no se puede publicar hasta que Novus
    confirme (con motivo) que se eliminó a propósito."""
    carga = models.ForeignKey(Carga, on_delete=models.CASCADE, related_name='eliminaciones_gasto')
    corr = models.CharField(max_length=40)
    contenido = models.JSONField(help_text='El gasto tal como estaba publicado')
    motivo = _texto()
    confirmada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    confirmada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['carga', 'corr']
        verbose_name = 'Gasto eliminado'
        verbose_name_plural = 'Gastos eliminados'

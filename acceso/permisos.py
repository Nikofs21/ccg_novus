"""Catálogo de permisos (fuente única) y verificación.

Novus (Usuario.es_novus) tiene siempre todos los permisos en todas las obras. Lo exclusivo de Novus (crear empresas,
obras y usuarios; cargas; publicar; cerrar período; exportar; comentar) no es un permiso asignable: se verifica con
`usuario.es_novus`.
"""

PERMISOS = {
    'obra.ver': 'Ver la obra (resumen y cuentas de costo)',
    'proyeccion.editar': 'Editar proyecciones',
    'historial.ver': 'Ver el historial de cambios',
    'detalle.ver': 'Ver el detalle línea a línea de gastos, OC y subcontratos',
}

# Roles base de clientes (acordado 02-12-2026). Administrador de obra y Oficina técnica tienen los mismos permisos;
# se separan para distinguirlos en el historial.
ROLES_BASE = {
    'administrador_obra': {
        'nombre': 'Administrador de obra',
        'varias_obras': False,
        'permisos': ['obra.ver', 'proyeccion.editar', 'historial.ver', 'detalle.ver'],
    },
    'oficina_tecnica': {
        'nombre': 'Oficina técnica',
        'varias_obras': False,
        'permisos': ['obra.ver', 'proyeccion.editar', 'historial.ver', 'detalle.ver'],
    },
    'gerencia': {
        'nombre': 'Gerencia',
        'varias_obras': True,
        'permite_cargo': True,
        'permisos': ['obra.ver', 'historial.ver', 'detalle.ver'],
    },
}


def membresia_activa(usuario, obra):
    from .models import MembresiaObra
    return MembresiaObra.objects.filter(usuario=usuario, obra=obra, activa=True).first()


def tiene_permiso(usuario, codigo, obra):
    """True si el usuario puede `codigo` en `obra`. Novus siempre puede."""
    if codigo not in PERMISOS:
        raise ValueError(f'Permiso desconocido: {codigo}')
    if not getattr(usuario, 'is_authenticated', False) or not usuario.is_active:
        return False
    if usuario.es_novus:
        return True
    if not usuario.rol_id or not membresia_activa(usuario, obra):
        return False
    return usuario.rol.permisos.filter(codigo=codigo).exists()


def obras_visibles(usuario):
    """Obras que el usuario puede ver: todas para Novus; las de sus membresías activas con 'obra.ver' para clientes."""
    from obras.models import Obra
    if usuario.es_novus:
        return Obra.objects.all()
    if not usuario.rol_id or not usuario.rol.permisos.filter(codigo='obra.ver').exists():
        return Obra.objects.none()
    return Obra.objects.filter(membresias__usuario=usuario, membresias__activa=True).distinct()

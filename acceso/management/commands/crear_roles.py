from django.core.management.base import BaseCommand
from django.db import transaction

from acceso.models import Permiso, Rol
from acceso.permisos import PERMISOS, ROLES_BASE


class Command(BaseCommand):
    help = 'Crea o actualiza el catálogo de permisos y los roles base de clientes. Se puede correr varias veces.'

    @transaction.atomic
    def handle(self, *args, **opts):
        for codigo, nombre in PERMISOS.items():
            Permiso.objects.update_or_create(codigo=codigo, defaults={'nombre': nombre})
        Permiso.objects.exclude(codigo__in=PERMISOS).delete()
        for codigo, d in ROLES_BASE.items():
            rol, creado = Rol.objects.get_or_create(codigo=codigo, defaults={
                'nombre': d['nombre'], 'varias_obras': d['varias_obras'], 'permite_cargo': d.get('permite_cargo', False)})
            if creado:
                # solo al crearlo: después los permisos de cada rol se administran desde el panel
                rol.permisos.set(Permiso.objects.filter(codigo__in=d['permisos']))
            self.stdout.write(f'{"creado" if creado else "ya existía"}: {rol.nombre} '
                              f'({", ".join(rol.permisos.values_list("codigo", flat=True))})')
        self.stdout.write(self.style.SUCCESS(f'{len(PERMISOS)} permisos y {len(ROLES_BASE)} roles base listos.'))

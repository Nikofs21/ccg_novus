"""Sube la carga inicial de una obra existente (una sola vez, después de publicar su primera carga).

    python manage.py importar_carga_inicial BEFCO 371 "carga inicial 371 San Francisco 2026-11-27.xlsx" --usuario nico@novus.cl
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from obras.models import Obra
from proyecciones.carga_inicial import importar_carga_inicial


class Command(BaseCommand):
    help = 'Importa la carga inicial (proyecciones del CCG y cierres históricos) de una obra.'

    def add_arguments(self, parser):
        parser.add_argument('empresa', help='código de la empresa (ej. BEFCO)')
        parser.add_argument('obra', help='código de la obra (ej. 371, B200)')
        parser.add_argument('archivo')
        parser.add_argument('--usuario', required=True, help='correo de un usuario Novus')

    def handle(self, *args, **o):
        try:
            obra = Obra.objects.get(empresa__codigo__iexact=o['empresa'], codigo__iexact=o['obra'])
        except Obra.DoesNotExist:
            raise CommandError(f'No existe la obra {o["obra"]} de la empresa {o["empresa"]}.')
        try:
            usuario = get_user_model().objects.get(email__iexact=o['usuario'])
        except get_user_model().DoesNotExist:
            raise CommandError(f'No existe el usuario {o["usuario"]}.')
        res = importar_carga_inicial(o['archivo'], obra, usuario)
        for nivel, hoja, detalle in res.validaciones:
            self.stdout.write(f'[{nivel}] {hoja + ": " if hoja else ""}{detalle}')
        if res.bloqueada:
            raise CommandError('La carga inicial NO se guardó.')
        self.stdout.write(self.style.SUCCESS('Carga inicial lista.'))

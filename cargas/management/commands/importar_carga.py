"""Sube un archivo de carga mientras no exista la pantalla de carga (paso 8).

    python manage.py importar_carga BEFCO 371 "carga 371 San Francisco 2026-11-27.xlsx" --usuario nico@novus.cl
    python manage.py importar_carga BEFCO 371 archivo.xlsx --usuario nico@novus.cl --publicar
    python manage.py importar_carga BEFCO 371 archivo.xlsx --usuario nico@novus.cl --confirmar-eliminaciones "motivo" --publicar
"""
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from cargas import servicios
from cargas.importador import importar
from obras.models import Obra


class Command(BaseCommand):
    help = 'Importa un archivo de carga (formato v1) a una obra; opcionalmente lo publica.'

    def add_arguments(self, parser):
        parser.add_argument('empresa', help='código de la empresa (ej. BEFCO)')
        parser.add_argument('obra', help='código de la obra (ej. 371, B200)')
        parser.add_argument('archivo')
        parser.add_argument('--usuario', required=True, help='correo de un usuario Novus')
        parser.add_argument('--confirmar-eliminaciones', metavar='MOTIVO', help='confirma los gastos que faltan respecto de la publicada')
        parser.add_argument('--publicar', action='store_true')

    def handle(self, *args, **o):
        try:
            obra = Obra.objects.get(empresa__codigo__iexact=o['empresa'], codigo__iexact=o['obra'])
        except Obra.DoesNotExist:
            raise CommandError(f'No existe la obra {o["obra"]} de la empresa {o["empresa"]}.')
        try:
            usuario = get_user_model().objects.get(email__iexact=o['usuario'])
        except get_user_model().DoesNotExist:
            raise CommandError(f'No existe el usuario {o["usuario"]}.')
        if not usuario.es_novus:
            raise CommandError('Solo un usuario Novus puede subir cargas.')

        res = importar(o['archivo'], obra, usuario, nombre_archivo=os.path.basename(o['archivo']))
        for nivel in ('bloquea', 'confirmar', 'aviso', 'info'):
            for _, hoja, detalle in res.de_nivel(nivel):
                self.stdout.write(f'[{nivel}] {hoja}: {detalle}')
        if res.bloqueada:
            raise CommandError('La carga NO se guardó: corrige el archivo y vuelve a subirlo.')
        carga = res.carga
        self.stdout.write(self.style.SUCCESS(f'Guardada como borrador: {carga} (id {carga.pk}); '
                                             f'{carga.gasto_set.count()} gastos, {carga.cambios_gasto.count()} cambios de gasto.'))
        try:
            if o['confirmar_eliminaciones']:
                servicios.confirmar_eliminaciones(carga, usuario, o['confirmar_eliminaciones'])
                self.stdout.write('Eliminaciones confirmadas.')
            if o['publicar']:
                servicios.publicar(carga, usuario)
                self.stdout.write(self.style.SUCCESS('Publicada.'))
        except servicios.ErrorCarga as e:
            raise CommandError(str(e))

"""Carga en los cierres históricos la utilidad de la empresa (UT BEFCO) que el CCG guarda mes a mes en la hoja "Datos".

    python manage.py cargar_utilidad_empresa BEFCO 375 "CCG 375 FDA 2026-12-16.xlsx"            (solo muestra)
    python manage.py cargar_utilidad_empresa BEFCO 375 "CCG 375 FDA 2026-12-16.xlsx" --aplicar

La hoja "Datos" tiene una fila de meses (aaaa-mm) y, debajo, las filas "UT Obra" y "UT Befco" (se buscan por su
nombre en la columna B, porque no están en la misma fila en todos los CCG). Como control, la UT Obra de cada mes debe
ser igual al resultado del cierre de la web; si algún mes no cuadra, no se carga nada. El archivo solo se lee.
"""
import datetime as dt

import openpyxl
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from obras.models import Obra
from proyecciones.models import Cierre

TOLERANCIA = 1  # peso


def _etiqueta(v):
    return str(v).strip().lower() if v is not None else ''


def _mes(v):
    if isinstance(v, (dt.datetime, dt.date)):
        return dt.date(v.year, v.month, 1)
    try:
        a, m = str(v).strip()[:7].split('-')
        return dt.date(int(a), int(m), 1)
    except (ValueError, AttributeError):
        return None


def leer_utilidades(filas):
    """filas: valores de la hoja Datos (lista de listas, columna A primero). Devuelve {mes: (ut_obra, ut_empresa)} con
    los meses que tienen UT de la empresa."""
    obra = empresa = None
    for i, f in enumerate(filas):
        e = _etiqueta(f[1] if len(f) > 1 else None)
        if e == 'ut obra' and obra is None:
            obra = i
        elif e.startswith('ut ') and e != 'ut obra' and empresa is None:
            empresa = i
    if obra is None or empresa is None or obra == 0:
        raise ValueError('La hoja Datos no tiene las filas "UT Obra" y "UT <empresa>".')
    meses = filas[obra - 1]
    res = {}
    for c in range(2, len(meses)):
        mes = _mes(meses[c])
        ut_emp = filas[empresa][c] if c < len(filas[empresa]) else None
        if mes is None or not isinstance(ut_emp, (int, float)):
            continue
        ut_obra = filas[obra][c] if c < len(filas[obra]) else None
        res[mes] = (ut_obra if isinstance(ut_obra, (int, float)) else None, float(ut_emp))
    return res


class Command(BaseCommand):
    help = 'Carga la utilidad de la empresa de los cierres anteriores desde la hoja Datos de un CCG (solo lo lee).'

    def add_arguments(self, parser):
        parser.add_argument('empresa', help='código de la empresa (ej. BEFCO)')
        parser.add_argument('obra', help='código de la obra (ej. 375)')
        parser.add_argument('archivo', help='CCG en Excel (no se modifica)')
        parser.add_argument('--aplicar', action='store_true', help='guarda; sin esto solo muestra lo que haría')
        parser.add_argument('--reemplazar', action='store_true', help='también los cierres que ya tienen el dato')

    def handle(self, *args, **o):
        try:
            obra = Obra.objects.get(empresa__codigo__iexact=o['empresa'], codigo__iexact=o['obra'])
        except Obra.DoesNotExist:
            raise CommandError(f'No existe la obra {o["obra"]} de la empresa {o["empresa"]}.')
        wb = openpyxl.load_workbook(o['archivo'], data_only=True, read_only=True)
        try:
            if 'Datos' not in wb.sheetnames:
                raise CommandError('El archivo no tiene la hoja "Datos".')
            filas = [list(r) for r in wb['Datos'].iter_rows(max_row=200, max_col=200, values_only=True)]
        finally:
            wb.close()
        try:
            datos = leer_utilidades(filas)
        except ValueError as e:
            raise CommandError(str(e))

        cierres = {c.periodo: c for c in Cierre.objects.filter(obra=obra, estado=Cierre.Estado.VIGENTE)}
        cambios, errores = [], []
        for mes, (ut_obra, ut_emp) in sorted(datos.items()):
            c = cierres.get(mes)
            if c is None:
                self.stdout.write(f'{mes:%Y-%m}: sin cierre en la web, se omite')
                continue
            if ut_obra is None or c.resultado is None or abs(ut_obra - c.resultado) > TOLERANCIA:
                errores.append(f'{mes:%Y-%m}: UT Obra del CCG {ut_obra} ≠ resultado del cierre {c.resultado}')
                continue
            if c.utilidad_empresa is not None and not o['reemplazar']:
                self.stdout.write(f'{mes:%Y-%m}: ya tiene {c.utilidad_empresa:,.0f}, se mantiene')
                continue
            cambios.append((c, ut_emp))
            self.stdout.write(f'{mes:%Y-%m}: utilidad empresa {ut_emp:,.0f} (UT Obra {ut_obra:,.0f} cuadra)')
        if errores:
            raise CommandError('No se cargó nada; la UT Obra no cuadra con la web:\n' + '\n'.join(errores))
        if not o['aplicar']:
            self.stdout.write(self.style.WARNING(f'{len(cambios)} cierres por cargar. Nada guardado (falta --aplicar).'))
            return
        with transaction.atomic():
            for c, v in cambios:
                c.utilidad_empresa = v
                c.save(update_fields=['utilidad_empresa'])
        self.stdout.write(self.style.SUCCESS(f'{len(cambios)} cierres actualizados.'))

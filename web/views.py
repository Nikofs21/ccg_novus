from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from acceso.permisos import obras_visibles


@login_required
def inicio(request):
    """Inicio provisorio (paso 2): quién soy y qué obras veo. Se reemplaza por el resumen en el paso 6."""
    obras = obras_visibles(request.user).select_related('empresa')
    return render(request, 'web/inicio.html', {'obras': obras})

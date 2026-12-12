from allauth.account.decorators import secure_admin_login
from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from web import views

# Sin login con contraseña, el panel de Django también exige entrar con Google (no queda una puerta con contraseña)
if not settings.LOGIN_CON_CONTRASENA:
    admin.site.login = secure_admin_login(admin.site.login)

admin.site.site_header = 'CCG Novus · Administración'
admin.site.site_title = 'CCG Novus'

urlpatterns = [
    path('admin/', admin.site.urls),
    path('cuentas/', include('allauth.urls')),
    path('', views.inicio, name='inicio'),
    path('obras/<int:obra_id>/', views.resumen, name='resumen'),
    path('obras/<int:obra_id>/cuentas/', views.cuentas, name='cuentas'),
    path('obras/<int:obra_id>/cuentas/<str:cc>/', views.ficha, name='ficha'),
    path('obras/<int:obra_id>/cuentas/<str:cc>/guardar/', views.guardar_proyeccion, name='guardar_proyeccion'),
    path('obras/<int:obra_id>/cuentas/<str:cc>/gastos/', views.gastos_mes, name='gastos_mes'),
    path('obras/<int:obra_id>/cuentas/<str:cc>/comentario/', views.comentario, name='comentario'),
]

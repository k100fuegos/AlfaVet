from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.dashboard_view, name="dashboard"),
    path("login/", views.AlfaVetLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("configuracion/", views.clinic_config_view, name="clinic_config"),
    path("usuarios/", views.user_list_view, name="user_list"),
    path("usuarios/nuevo/", views.user_create_view, name="user_create"),
    path("usuarios/<int:pk>/editar/", views.user_update_view, name="user_update"),
    path("usuarios/<int:pk>/estado/", views.user_toggle_active_view, name="user_toggle_active"),
    path("auditoria/", views.audit_log_list_view, name="audit_list"),
]


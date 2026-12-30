from django.urls import path

from . import views

app_name = "clients"

urlpatterns = [
    path("", views.client_directory_view, name="directory"),
    path("nuevo/", views.owner_create_view, name="owner_create"),
    path("<int:pk>/", views.owner_detail_view, name="owner_detail"),
    path("<int:pk>/editar/", views.owner_update_view, name="owner_update"),
    path("<int:pk>/estado/", views.owner_toggle_active_view, name="owner_toggle_active"),
    path("mascotas/nueva/", views.pet_create_view, name="pet_create"),
    path("<int:owner_pk>/mascotas/nueva/", views.pet_create_view, name="pet_create_for_owner"),
    path("mascotas/<int:pk>/", views.pet_detail_view, name="pet_detail"),
    path("mascotas/<int:pk>/editar/", views.pet_update_view, name="pet_update"),
    path("mascotas/<int:pk>/estado/", views.pet_toggle_active_view, name="pet_toggle_active"),
    path("mascotas/<int:pet_pk>/alertas/nueva/", views.pet_alert_create_view, name="pet_alert_create"),
    path("alertas/<int:pk>/resolver/", views.pet_alert_deactivate_view, name="pet_alert_resolve"),
]


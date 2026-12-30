from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.catalog_list_view, name="catalog_list"),
    path("nuevo/", views.item_create_view, name="item_create"),
    path("kardex/", views.kardex_list_view, name="kardex_list"),
    path("alertas/", views.inventory_alerts_view, name="alerts"),
    path("importar/", views.catalog_import_view, name="import"),
    path("importar/plantilla/", views.catalog_import_template_view, name="import_template"),
    path("<int:pk>/", views.item_detail_view, name="item_detail"),
    path("<int:pk>/editar/", views.item_update_view, name="item_update"),
    path("<int:pk>/estado/", views.item_toggle_active_view, name="item_toggle_active"),
    path("<int:pk>/movimiento/", views.stock_movement_create_view, name="stock_movement_create"),
]


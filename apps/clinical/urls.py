from django.urls import path

from . import views

app_name = "clinical"

urlpatterns = [
    path("", views.clinical_home_view, name="home"),
    path("consultas/nueva/", views.consultation_create_view, name="consultation_create"),
    path("consultas/<int:pk>/", views.consultation_detail_view, name="consultation_detail"),
    path("consultas/<int:pk>/editar/", views.consultation_update_view, name="consultation_update"),
    path("consultas/<int:pk>/receta/", views.prescription_print_view, name="prescription_print"),
    path("consultas/<int:pk>/adjuntos/nuevo/", views.attachment_upload_view, name="attachment_upload"),
    path("consultas/<int:pk>/enviar-pos/", views.consultation_charge_order_view, name="consultation_charge_order"),
    path("citas/<int:appointment_pk>/enviar-pos/", views.appointment_charge_order_view, name="appointment_charge_order"),
    path("mascotas/<int:pet_pk>/preventivo/nuevo/", views.preventive_create_view, name="preventive_create"),
    path("mascotas/<int:pet_pk>/carnet/", views.preventive_card_print_view, name="preventive_card_print"),
    path("ordenes-pendientes/", views.pending_charge_orders_view, name="pending_orders"),
    path("ordenes/<int:pk>/anular/", views.charge_order_cancel_view, name="charge_order_cancel"),
]


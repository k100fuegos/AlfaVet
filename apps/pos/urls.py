from django.urls import path

from . import views

app_name = "pos"

urlpatterns = [
    path("", views.pos_terminal_view, name="terminal"),
    path("cobrar/", views.pos_checkout_view, name="checkout"),
    path("caja/", views.cash_session_view, name="cash_session"),
    path("caja/abrir/", views.cash_session_open_view, name="cash_open"),
    path("caja/movimiento/", views.cash_movement_create_view, name="cash_movement"),
    path("caja/cerrar/", views.cash_session_close_view, name="cash_close"),
    path("ventas/", views.sale_list_view, name="sale_list"),
    path("ventas/<int:pk>/", views.sale_detail_view, name="sale_detail"),
    path("ventas/<int:pk>/anular/", views.sale_void_view, name="sale_void"),
    path("ventas/<int:pk>/ticket/", views.ticket_print_view, name="ticket_print"),
]


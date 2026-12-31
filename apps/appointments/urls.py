from django.urls import path

from . import views

app_name = "appointments"

urlpatterns = [
    path("", views.waiting_room_view, name="waiting_room"),
    path("calendario/", views.calendar_view, name="calendar"),
    path("api/eventos/", views.calendar_events_json_view, name="calendar_events"),
    path("nueva/", views.appointment_create_view, name="create"),
    path("walk-in/", views.walk_in_create_view, name="walk_in"),
    path("<int:pk>/", views.appointment_detail_view, name="detail"),
    path("<int:pk>/editar/", views.appointment_update_view, name="update"),
    path("<int:pk>/estado/", views.appointment_status_view, name="change_status"),
]


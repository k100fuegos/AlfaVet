from django.contrib import admin

from .models import Appointment


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("start_datetime", "pet", "appointment_type", "status", "assigned_to", "is_walk_in")
    list_filter = ("appointment_type", "status", "is_walk_in")
    search_fields = ("pet__name", "pet__code", "pet__owner__full_name", "reason")


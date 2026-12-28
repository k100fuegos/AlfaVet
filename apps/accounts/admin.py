from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import AuditLog, ClinicConfig, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "first_name", "last_name", "role", "is_active", "is_staff")
    list_filter = ("role", "is_active", "is_staff")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Rol y contacto en AlfaVet", {"fields": ("role", "phone")}),
    )


@admin.register(ClinicConfig)
class ClinicConfigAdmin(admin.ModelAdmin):
    list_display = ("clinic_name", "currency_symbol", "tax_rate", "tax_mode", "ticket_format", "updated_at")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "action", "model_name", "object_id", "ip_address")
    list_filter = ("action", "model_name")
    search_fields = ("detail", "object_id", "user__username")
    readonly_fields = ("user", "action", "model_name", "object_id", "detail", "ip_address", "created_at")


from django.contrib import admin

from .models import Owner, Pet, PetAlert, Species


@admin.register(Species)
class SpeciesAdmin(admin.ModelAdmin):
    list_display = ("name", "icon_class", "is_active")
    list_filter = ("is_active",)


class PetAlertInline(admin.TabularInline):
    model = PetAlert
    extra = 0
    fields = ("severity", "label", "notes", "is_active", "created_by", "created_at")
    readonly_fields = ("created_at",)


@admin.register(Owner)
class OwnerAdmin(admin.ModelAdmin):
    list_display = ("full_name", "phone_whatsapp", "document_id", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("full_name", "phone_whatsapp", "secondary_phone", "document_id")


@admin.register(Pet)
class PetAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "species", "breed", "owner", "current_weight_kg", "is_active")
    list_filter = ("species", "sex", "reproductive_status", "is_active", "is_deceased")
    search_fields = ("code", "name", "microchip", "owner__full_name", "owner__phone_whatsapp")
    inlines = [PetAlertInline]


@admin.register(PetAlert)
class PetAlertAdmin(admin.ModelAdmin):
    list_display = ("pet", "severity", "label", "is_active", "created_at")
    list_filter = ("severity", "is_active")
    search_fields = ("pet__name", "pet__code", "label")


from django.contrib import admin

from .models import ChargeOrder, ChargeOrderItem, ClinicalAttachment, Consultation, PreventiveRecord


class ChargeOrderItemInline(admin.TabularInline):
    model = ChargeOrderItem
    extra = 0


@admin.register(Consultation)
class ConsultationAdmin(admin.ModelAdmin):
    list_display = ("id", "consultation_date", "pet", "vet", "weight_kg", "next_control_date")
    search_fields = ("pet__name", "pet__code", "subjective", "assessment")


@admin.register(PreventiveRecord)
class PreventiveRecordAdmin(admin.ModelAdmin):
    list_display = ("applied_date", "pet", "record_type", "product_name", "next_due_date", "applied_by")
    list_filter = ("record_type", "reminder_sent")
    search_fields = ("pet__name", "product_name", "batch_number")


@admin.register(ClinicalAttachment)
class ClinicalAttachmentAdmin(admin.ModelAdmin):
    list_display = ("title", "consultation", "uploaded_by", "uploaded_at")


@admin.register(ChargeOrder)
class ChargeOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "pet", "owner", "status", "created_by", "created_at")
    list_filter = ("status",)
    inlines = [ChargeOrderItemInline]


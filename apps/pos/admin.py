from django.contrib import admin

from .models import CashMovement, CashRegisterSession, Sale, SaleItem, SalePayment


class SaleItemInline(admin.TabularInline):
    model = SaleItem
    extra = 0
    readonly_fields = ("catalog_item", "description_snapshot", "quantity", "unit_price", "line_total")


class SalePaymentInline(admin.TabularInline):
    model = SalePayment
    extra = 0
    readonly_fields = ("method", "amount", "tendered_amount", "change_amount", "reference")


@admin.register(CashRegisterSession)
class CashRegisterSessionAdmin(admin.ModelAdmin):
    list_display = ("id", "opened_by", "opened_at", "opening_amount", "status", "expected_cash", "counted_cash", "difference")
    list_filter = ("status",)


@admin.register(CashMovement)
class CashMovementAdmin(admin.ModelAdmin):
    list_display = ("created_at", "session", "movement_type", "amount", "reason", "created_by")
    list_filter = ("movement_type",)


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ("sale_number", "created_at", "customer_name_snapshot", "total", "status", "created_by")
    list_filter = ("status", "tax_mode_snapshot")
    search_fields = ("sale_number", "customer_name_snapshot")
    inlines = [SaleItemInline, SalePaymentInline]


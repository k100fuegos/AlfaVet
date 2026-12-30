from django.contrib import admin

from .models import CatalogItem, Category, StockMovement


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "is_service_category", "is_active")
    list_filter = ("is_service_category", "is_active")


@admin.register(CatalogItem)
class CatalogItemAdmin(admin.ModelAdmin):
    list_display = ("name", "item_type", "sku_barcode", "category", "sale_price", "stock_quantity", "expiration_date", "is_active")
    list_filter = ("item_type", "category", "allow_fractional", "is_tax_exempt", "is_active")
    search_fields = ("name", "sku_barcode", "batch_number")


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("created_at", "item", "movement_type", "quantity", "previous_stock", "new_stock", "created_by")
    list_filter = ("movement_type",)
    search_fields = ("item__name", "reference", "reason")
    readonly_fields = ("item", "movement_type", "quantity", "previous_stock", "new_stock", "unit_cost", "created_by", "created_at")


from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class Category(models.Model):
    name = models.CharField("Categoría", max_length=100, unique=True, db_column="nombre")
    description = models.CharField("Descripción", max_length=255, blank=True, db_column="descripcion")
    is_service_category = models.BooleanField("Categoría de servicios", default=False, db_column="es_categoria_servicio")
    is_active = models.BooleanField("Activa", default=True, db_column="activa")

    class Meta:
        db_table = "inventario_categoria"
        verbose_name = "Categoría"
        verbose_name_plural = "Categorías"
        ordering = ["is_service_category", "name"]

    def __str__(self) -> str:
        return self.name


class CatalogItem(models.Model):
    class ItemType(models.TextChoices):
        PRODUCT = "PRODUCT", "Producto Físico"
        SERVICE = "SERVICE", "Servicio"

    item_type = models.CharField(
        "Tipo",
        max_length=15,
        choices=ItemType.choices,
        default=ItemType.PRODUCT,
        db_index=True,
        db_column="tipo_articulo",
    )
    sku_barcode = models.CharField(
        "Código de barras / SKU",
        max_length=64,
        null=True,
        blank=True,
        unique=True,
        db_index=True,
        db_column="codigo_barras_sku",
    )
    name = models.CharField("Nombre del producto o servicio", max_length=160, db_index=True, db_column="nombre")
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="items",
        verbose_name="Categoría",
        db_column="categoria_id",
    )
    description = models.TextField("Descripción", blank=True, db_column="descripcion")
    unit_label = models.CharField("Unidad de medida", max_length=30, default="Unidad", db_column="unidad_medida")
    allow_fractional = models.BooleanField(
        "Permitir venta fraccionada / a granel",
        default=False,
        help_text="Activar para alimentos por kg/lb o medicamentos por pastilla/mL.",
        db_column="permite_fraccionado",
    )
    cost_price = models.DecimalField(
        "Precio costo ($)",
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        db_column="precio_costo",
    )
    sale_price = models.DecimalField(
        "Precio venta ($)",
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        db_column="precio_venta",
    )
    is_tax_exempt = models.BooleanField(
        "Exento de IVA",
        default=False,
        db_column="exento_iva",
    )
    stock_quantity = models.DecimalField(
        "Stock actual",
        max_digits=10,
        decimal_places=3,
        default=Decimal("0.000"),
        db_column="cantidad_stock",
    )
    min_stock = models.DecimalField(
        "Stock mínimo (alerta)",
        max_digits=10,
        decimal_places=3,
        default=Decimal("0.000"),
        db_column="stock_minimo",
    )
    batch_number = models.CharField("Lote", max_length=60, blank=True, db_column="numero_lote")
    expiration_date = models.DateField(
        "Fecha de vencimiento",
        null=True,
        blank=True,
        db_index=True,
        db_column="fecha_vencimiento",
    )
    is_active = models.BooleanField("Activo", default=True, db_column="activo")
    created_at = models.DateTimeField("Fecha de creación", auto_now_add=True, db_column="fecha_creacion")
    updated_at = models.DateTimeField("Última actualización", auto_now=True, db_column="fecha_actualizacion")

    class Meta:
        db_table = "inventario_articulo_catalogo"
        verbose_name = "Ítem de Catálogo"
        verbose_name_plural = "Ítems de Catálogo"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.get_item_type_display()})"

    def save(self, *args, **kwargs):
        if self.sku_barcode is not None:
            cleaned = self.sku_barcode.strip()
            self.sku_barcode = cleaned or None
        super().save(*args, **kwargs)

    @property
    def is_product(self) -> bool:
        return self.item_type == self.ItemType.PRODUCT

    @property
    def is_service(self) -> bool:
        return self.item_type == self.ItemType.SERVICE

    @property
    def is_low_stock(self) -> bool:
        return self.is_product and self.min_stock > 0 and self.stock_quantity <= self.min_stock

    @property
    def days_to_expire(self) -> int | None:
        if not self.is_product or not self.expiration_date:
            return None
        return (self.expiration_date - timezone.localdate()).days

    @property
    def expiry_status(self) -> str:
        days = self.days_to_expire
        if days is None:
            return "NONE"
        if days < 0:
            return "EXPIRED"
        if days <= 30:
            return "CRITICAL"
        if days <= 60:
            return "WARNING"
        return "OK"

    @property
    def profit_margin(self) -> Decimal:
        return self.sale_price - self.cost_price


class StockMovement(models.Model):
    class MovementType(models.TextChoices):
        PURCHASE_IN = "PURCHASE_IN", "Ingreso / Compra"
        SALE_OUT = "SALE_OUT", "Salida por Venta POS"
        CLINICAL_OUT = "CLINICAL_OUT", "Consumo / Aplicación Clínica"
        ADJUSTMENT_IN = "ADJUSTMENT_IN", "Ajuste Positivo (+)"
        ADJUSTMENT_OUT = "ADJUSTMENT_OUT", "Ajuste Negativo / Merma (-)"
        EXPIRED_LOSS = "EXPIRED_LOSS", "Baja por Caducidad (-)"
        VOID_RETURN = "VOID_RETURN", "Devolución por Anulación (+)"

    item = models.ForeignKey(
        CatalogItem,
        on_delete=models.PROTECT,
        related_name="movements",
        verbose_name="Producto",
        db_column="articulo_id",
    )
    movement_type = models.CharField(
        "Tipo de movimiento",
        max_length=20,
        choices=MovementType.choices,
        db_index=True,
        db_column="tipo_movimiento",
    )
    quantity = models.DecimalField("Cantidad (+/-)", max_digits=10, decimal_places=3, db_column="cantidad")
    previous_stock = models.DecimalField("Stock anterior", max_digits=10, decimal_places=3, db_column="stock_anterior")
    new_stock = models.DecimalField("Stock nuevo", max_digits=10, decimal_places=3, db_column="stock_nuevo")
    unit_cost = models.DecimalField("Costo unitario ($)", max_digits=10, decimal_places=2, null=True, blank=True, db_column="costo_unitario")
    batch_number = models.CharField("Lote", max_length=60, blank=True, db_column="numero_lote")
    expiration_date = models.DateField("Vencimiento", null=True, blank=True, db_column="fecha_vencimiento")
    reason = models.CharField("Motivo / Observación", max_length=255, blank=True, db_column="motivo")
    reference = models.CharField("Referencia", max_length=100, blank=True, db_column="referencia")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
        verbose_name="Registrado por",
        db_column="creado_por_id",
    )
    created_at = models.DateTimeField("Fecha y hora", auto_now_add=True, db_column="fecha_creacion")

    class Meta:
        db_table = "inventario_movimiento_stock"
        verbose_name = "Movimiento de Kardex"
        verbose_name_plural = "Movimientos de Kardex"
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.item.name} | {self.get_movement_type_display()} | {self.quantity}"


import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from apps.clients.models import Owner
from apps.clinical.models import ChargeOrder
from apps.inventory.models import CatalogItem


class CashRegisterSession(models.Model):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Abierta"
        CLOSED = "CLOSED", "Cerrada"

    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cash_sessions_opened",
        verbose_name="Abierta por",
        db_column="abierta_por_id",
    )
    opened_at = models.DateTimeField("Fecha de apertura", auto_now_add=True, db_column="fecha_apertura")
    opening_amount = models.DecimalField(
        "Monto inicial de caja ($)",
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        db_column="monto_inicial",
    )

    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cash_sessions_closed",
        verbose_name="Cerrada por",
        db_column="cerrada_por_id",
    )
    closed_at = models.DateTimeField("Fecha de cierre", null=True, blank=True, db_column="fecha_cierre")
    expected_cash = models.DecimalField(
        "Efectivo esperado ($)",
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        db_column="efectivo_esperado",
    )
    counted_cash = models.DecimalField(
        "Efectivo contado ($)",
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        db_column="efectivo_contado",
    )
    difference = models.DecimalField(
        "Diferencia ($)",
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        db_column="diferencia",
    )
    status = models.CharField(
        "Estado",
        max_length=10,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
        db_column="estado",
    )
    closing_notes = models.TextField("Observaciones de cierre", blank=True, db_column="notas_cierre")

    class Meta:
        db_table = "pos_sesion_caja"
        verbose_name = "Sesión de Caja"
        verbose_name_plural = "Sesiones de Caja"
        ordering = ["-opened_at"]

    def __str__(self) -> str:
        return f"Caja #{self.pk} ({self.get_status_display()}) - {timezone.localtime(self.opened_at):%d/%m/%Y %H:%M}"

    def calculate_summary(self) -> dict:
        completed_sales = self.sales.filter(status=Sale.Status.COMPLETED)
        voided_count = self.sales.filter(status=Sale.Status.VOIDED).count()

        payments_qs = SalePayment.objects.filter(sale__in=completed_sales)
        by_method = {}
        for method_code, _ in SalePayment.Method.choices:
            agg = payments_qs.filter(method=method_code).aggregate(total=Sum("amount"))["total"]
            by_method[method_code] = agg or Decimal("0.00")

        cash_in = self.movements.filter(movement_type=CashMovement.MovementType.CASH_IN).aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")
        cash_out = self.movements.filter(movement_type=CashMovement.MovementType.CASH_OUT).aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")

        total_sales_amount = completed_sales.aggregate(total=Sum("total"))["total"] or Decimal("0.00")
        expected_cash = self.opening_amount + by_method["CASH"] + cash_in - cash_out

        return {
            "sales_count": completed_sales.count(),
            "voided_count": voided_count,
            "total_sales": total_sales_amount,
            "cash_sales": by_method["CASH"],
            "card_sales": by_method["CARD"],
            "transfer_sales": by_method["TRANSFER"],
            "qr_sales": by_method["QR"],
            "cash_in": cash_in,
            "cash_out": cash_out,
            "expected_cash": expected_cash,
        }


class CashMovement(models.Model):
    class MovementType(models.TextChoices):
        CASH_IN = "CASH_IN", "Ingreso a Caja (+)"
        CASH_OUT = "CASH_OUT", "Egreso / Gasto Menor (-)"

    session = models.ForeignKey(
        CashRegisterSession,
        on_delete=models.PROTECT,
        related_name="movements",
        verbose_name="Sesión de caja",
        db_column="sesion_id",
    )
    movement_type = models.CharField("Tipo", max_length=15, choices=MovementType.choices, db_column="tipo_movimiento")
    amount = models.DecimalField("Monto ($)", max_digits=10, decimal_places=2, db_column="monto")
    reason = models.CharField("Motivo", max_length=200, db_column="motivo")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cash_movements",
        verbose_name="Registrado por",
        db_column="creado_por_id",
    )
    created_at = models.DateTimeField("Fecha y hora", auto_now_add=True, db_column="fecha_creacion")

    class Meta:
        db_table = "pos_movimiento_caja"
        verbose_name = "Movimiento de Caja"
        verbose_name_plural = "Movimientos de Caja"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.get_movement_type_display()} ${self.amount} - {self.reason}"


class Sale(models.Model):
    class Status(models.TextChoices):
        COMPLETED = "COMPLETED", "Completada"
        VOIDED = "VOIDED", "Anulada"

    sale_number = models.CharField(
        "Número de venta",
        max_length=30,
        unique=True,
        editable=False,
        db_index=True,
        db_column="numero_venta",
    )
    session = models.ForeignKey(
        CashRegisterSession,
        on_delete=models.PROTECT,
        related_name="sales",
        verbose_name="Sesión de caja",
        db_column="sesion_id",
    )
    owner = models.ForeignKey(
        Owner,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sales",
        verbose_name="Cliente / Tutor",
        db_column="dueno_id",
    )
    charge_order = models.OneToOneField(
        ChargeOrder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sale",
        verbose_name="Orden clínica origen",
        db_column="orden_cobro_id",
    )
    customer_name_snapshot = models.CharField(
        "Nombre en ticket",
        max_length=160,
        default="Cliente de Mostrador",
        db_column="nombre_cliente_ticket",
    )

    tax_rate_snapshot = models.DecimalField("Tasa IVA (%)", max_digits=5, decimal_places=2, default=Decimal("13.00"), db_column="tasa_iva_aplicada")
    tax_mode_snapshot = models.CharField("Modo IVA", max_length=15, default="INCLUDED", db_column="modo_iva_aplicado")
    exempt_subtotal = models.DecimalField("Ventas exentas ($)", max_digits=10, decimal_places=2, default=Decimal("0.00"), db_column="subtotal_exento")
    taxable_subtotal = models.DecimalField("Subtotal gravado neto ($)", max_digits=10, decimal_places=2, default=Decimal("0.00"), db_column="subtotal_gravado")
    subtotal = models.DecimalField("Subtotal ($)", max_digits=10, decimal_places=2, default=Decimal("0.00"), db_column="subtotal")
    discount_total = models.DecimalField("Descuento ($)", max_digits=10, decimal_places=2, default=Decimal("0.00"), db_column="total_descuento")
    tax_total = models.DecimalField("IVA ($)", max_digits=10, decimal_places=2, default=Decimal("0.00"), db_column="total_iva")
    total = models.DecimalField("Total ($)", max_digits=10, decimal_places=2, default=Decimal("0.00"), db_column="total")
    total_received = models.DecimalField("Total recibido ($)", max_digits=10, decimal_places=2, default=Decimal("0.00"), db_column="total_recibido")
    change_due = models.DecimalField("Vuelto / Cambio ($)", max_digits=10, decimal_places=2, default=Decimal("0.00"), db_column="vuelto")

    status = models.CharField(
        "Estado",
        max_length=15,
        choices=Status.choices,
        default=Status.COMPLETED,
        db_index=True,
        db_column="estado",
    )
    notes = models.CharField("Notas", max_length=255, blank=True, db_column="notas")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sales_created",
        verbose_name="Cajero",
        db_column="creado_por_id",
    )
    created_at = models.DateTimeField("Fecha de venta", auto_now_add=True, db_index=True, db_column="fecha_creacion")

    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sales_voided",
        verbose_name="Anulada por",
        db_column="anulada_por_id",
    )
    voided_at = models.DateTimeField("Fecha de anulación", null=True, blank=True, db_column="fecha_anulacion")
    void_reason = models.CharField("Motivo de anulación", max_length=255, blank=True, db_column="motivo_anulacion")

    class Meta:
        db_table = "pos_venta"
        verbose_name = "Venta POS"
        verbose_name_plural = "Ventas POS"
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.sale_number} - {self.customer_name_snapshot} (${self.total})"

    def save(self, *args, **kwargs):
        is_new = self.pk is None and not self.sale_number
        if is_new:
            self.sale_number = f"TMP-{uuid.uuid4().hex[:12].upper()}"
        super().save(*args, **kwargs)
        if is_new:
            year = timezone.localtime(self.created_at).year
            final_number = f"V-{year}-{self.pk:05d}"
            type(self).objects.filter(pk=self.pk).update(sale_number=final_number)
            self.sale_number = final_number


class SaleItem(models.Model):
    sale = models.ForeignKey(
        Sale,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="Venta",
        db_column="venta_id",
    )
    catalog_item = models.ForeignKey(
        CatalogItem,
        on_delete=models.PROTECT,
        related_name="sale_items",
        verbose_name="Ítem",
        db_column="articulo_catalogo_id",
    )
    description_snapshot = models.CharField("Descripción", max_length=160, db_column="descripcion_ticket")
    unit_label_snapshot = models.CharField("Unidad", max_length=30, default="Unidad", db_column="unidad_ticket")
    quantity = models.DecimalField("Cantidad", max_digits=10, decimal_places=3, db_column="cantidad")
    unit_price = models.DecimalField("Precio unitario ($)", max_digits=10, decimal_places=2, db_column="precio_unitario")
    cost_snapshot = models.DecimalField("Costo unitario ($)", max_digits=10, decimal_places=2, default=Decimal("0.00"), db_column="costo_unitario_snapshot")
    discount = models.DecimalField("Descuento línea ($)", max_digits=10, decimal_places=2, default=Decimal("0.00"), db_column="descuento")
    is_tax_exempt = models.BooleanField("Exento de IVA", default=False, db_column="exento_iva")
    line_total = models.DecimalField("Total línea ($)", max_digits=10, decimal_places=2, db_column="total_linea")

    class Meta:
        db_table = "pos_detalle_venta"
        verbose_name = "Detalle de Venta"
        verbose_name_plural = "Detalles de Venta"

    def __str__(self) -> str:
        return f"{self.description_snapshot} x {self.quantity}"


class SalePayment(models.Model):
    class Method(models.TextChoices):
        CASH = "CASH", "Efectivo"
        CARD = "CARD", "Tarjeta"
        TRANSFER = "TRANSFER", "Transferencia"
        QR = "QR", "Pago QR / Billetera"

    sale = models.ForeignKey(
        Sale,
        on_delete=models.CASCADE,
        related_name="payments",
        verbose_name="Venta",
        db_column="venta_id",
    )
    method = models.CharField("Método de pago", max_length=15, choices=Method.choices, db_column="metodo_pago")
    amount = models.DecimalField("Monto aplicado ($)", max_digits=10, decimal_places=2, db_column="monto")
    tendered_amount = models.DecimalField("Monto recibido ($)", max_digits=10, decimal_places=2, db_column="monto_recibido")
    change_amount = models.DecimalField("Vuelto ($)", max_digits=10, decimal_places=2, default=Decimal("0.00"), db_column="vuelto")
    reference = models.CharField("Referencia", max_length=80, blank=True, db_column="referencia")

    class Meta:
        db_table = "pos_pago_venta"
        verbose_name = "Pago de Venta"
        verbose_name_plural = "Pagos de Venta"

    def __str__(self) -> str:
        return f"{self.get_method_display()} ${self.amount}"


from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.clients.models import Owner, Pet
from apps.inventory.models import CatalogItem


class Consultation(models.Model):
    pet = models.ForeignKey(
        Pet,
        on_delete=models.PROTECT,
        related_name="consultations",
        verbose_name="Mascota",
        db_column="mascota_id",
    )
    appointment = models.OneToOneField(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="consultation",
        verbose_name="Cita asociada",
        db_column="cita_id",
    )
    vet = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="consultations",
        verbose_name="Veterinario",
        db_column="veterinario_id",
    )
    consultation_date = models.DateTimeField(
        "Fecha y hora de consulta",
        default=timezone.now,
        db_index=True,
        db_column="fecha_consulta",
    )

    # Triaje / Constantes Vitales
    weight_kg = models.DecimalField("Peso (kg)", max_digits=6, decimal_places=2, null=True, blank=True, db_column="peso_kg")
    temperature_c = models.DecimalField("Temperatura (°C)", max_digits=4, decimal_places=1, null=True, blank=True, db_column="temperatura_c")
    heart_rate = models.PositiveIntegerField("Frec. Cardíaca (lpm)", null=True, blank=True, db_column="frecuencia_cardiaca")
    respiratory_rate = models.PositiveIntegerField("Frec. Respiratoria (rpm)", null=True, blank=True, db_column="frecuencia_respiratoria")
    body_condition = models.CharField("Condición corporal", max_length=40, blank=True, db_column="condicion_corporal")

    # Estructura SOAP
    subjective = models.TextField("S — Motivo de consulta / Anamnesis", db_column="subjetivo")
    objective = models.TextField("O — Examen físico / Hallazgos", blank=True, db_column="objetivo")
    assessment = models.TextField("A — Evaluación / Diagnóstico", blank=True, db_column="evaluacion_diagnostico")
    plan_internal = models.TextField("P — Plan clínico interno / Procedimientos", blank=True, db_column="plan_interno")
    prescription_text = models.TextField(
        "Receta / Indicaciones para el tutor",
        blank=True,
        help_text="Este texto se imprimirá en la receta médica entregada al dueño.",
        db_column="texto_receta",
    )
    next_control_date = models.DateField("Próximo control sugerido", null=True, blank=True, db_column="fecha_proximo_control")

    created_at = models.DateTimeField("Fecha de registro", auto_now_add=True, db_column="fecha_creacion")
    updated_at = models.DateTimeField("Última actualización", auto_now=True, db_column="fecha_actualizacion")

    class Meta:
        db_table = "clinica_consulta"
        verbose_name = "Consulta Médica"
        verbose_name_plural = "Consultas Médicas"
        ordering = ["-consultation_date", "-id"]

    def __str__(self) -> str:
        return f"Consulta #{self.pk} - {self.pet.name} ({timezone.localtime(self.consultation_date):%d/%m/%Y})"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.weight_kg is not None and self.pet_id:
            Pet.objects.filter(pk=self.pet_id).update(current_weight_kg=self.weight_kg)


class PreventiveRecord(models.Model):
    class RecordType(models.TextChoices):
        VACCINE = "VACCINE", "Vacuna"
        DEWORMING = "DEWORMING", "Desparasitación Interna"
        FLEA_TICK = "FLEA_TICK", "Antipulgas / Garrapatas"

    pet = models.ForeignKey(
        Pet,
        on_delete=models.PROTECT,
        related_name="preventive_records",
        verbose_name="Mascota",
        db_column="mascota_id",
    )
    consultation = models.ForeignKey(
        Consultation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="preventive_records",
        verbose_name="Consulta asociada",
        db_column="consulta_id",
    )
    record_type = models.CharField(
        "Tipo",
        max_length=20,
        choices=RecordType.choices,
        default=RecordType.VACCINE,
        db_index=True,
        db_column="tipo_registro",
    )
    catalog_item = models.ForeignKey(
        CatalogItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="preventive_applications",
        verbose_name="Producto del catálogo",
        db_column="articulo_catalogo_id",
    )
    product_name = models.CharField("Vacuna / Producto aplicado", max_length=140, blank=True, db_column="nombre_producto")
    batch_number = models.CharField("Lote", max_length=60, blank=True, db_column="numero_lote")
    dose = models.CharField("Dosis", max_length=60, blank=True, db_column="dosis")
    weight_at_application = models.DecimalField("Peso al aplicar (kg)", max_digits=6, decimal_places=2, null=True, blank=True, db_column="peso_aplicacion_kg")
    applied_date = models.DateField("Fecha de aplicación", default=timezone.localdate, db_index=True, db_column="fecha_aplicacion")
    next_due_date = models.DateField("Próximo refuerzo", null=True, blank=True, db_index=True, db_column="fecha_proximo_refuerzo")
    reminder_sent = models.BooleanField("Recordatorio enviado", default=False, db_column="recordatorio_enviado")
    notes = models.CharField("Observaciones", max_length=255, blank=True, db_column="notas")
    applied_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="preventive_records_applied",
        verbose_name="Aplicado por",
        db_column="aplicado_por_id",
    )
    created_at = models.DateTimeField("Fecha de registro", auto_now_add=True, db_column="fecha_creacion")

    class Meta:
        db_table = "clinica_registro_preventivo"
        verbose_name = "Registro Preventivo"
        verbose_name_plural = "Registros Preventivos"
        ordering = ["-applied_date", "-id"]

    def __str__(self) -> str:
        return f"{self.pet.name} - {self.get_record_type_display()}: {self.product_name}"

    def save(self, *args, **kwargs):
        if self.catalog_item:
            if not self.product_name.strip():
                self.product_name = self.catalog_item.name
            if not self.batch_number.strip() and self.catalog_item.batch_number:
                self.batch_number = self.catalog_item.batch_number
        super().save(*args, **kwargs)

    @property
    def days_until_due(self) -> int | None:
        if not self.next_due_date:
            return None
        return (self.next_due_date - timezone.localdate()).days

    @property
    def due_status(self) -> str:
        days = self.days_until_due
        if days is None:
            return "NONE"
        if days < 0:
            return "OVERDUE"
        if days <= 7:
            return "DUE_SOON"
        return "UPCOMING"


class ClinicalAttachment(models.Model):
    consultation = models.ForeignKey(
        Consultation,
        on_delete=models.CASCADE,
        related_name="attachments",
        verbose_name="Consulta",
        db_column="consulta_id",
    )
    file = models.FileField("Archivo", upload_to="clinical/%Y/%m/", db_column="archivo")
    title = models.CharField("Título / Descripción", max_length=140, db_column="titulo")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="clinical_attachments_uploaded",
        verbose_name="Subido por",
        db_column="subido_por_id",
    )
    uploaded_at = models.DateTimeField("Fecha de carga", auto_now_add=True, db_column="fecha_carga")

    class Meta:
        db_table = "clinica_adjunto_clinico"
        verbose_name = "Adjunto Clínico"
        verbose_name_plural = "Adjuntos Clínicos"
        ordering = ["-uploaded_at"]

    def __str__(self) -> str:
        return self.title

    @property
    def is_image(self) -> bool:
        ext = Path(self.file.name).suffix.lower()
        return ext in {".jpg", ".jpeg", ".png", ".webp", ".gif"}


class ChargeOrder(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pendiente de Cobro"
        PAID = "PAID", "Cobrada"
        CANCELLED = "CANCELLED", "Anulada"

    pet = models.ForeignKey(
        Pet,
        on_delete=models.PROTECT,
        related_name="charge_orders",
        verbose_name="Mascota",
        db_column="mascota_id",
    )
    owner = models.ForeignKey(
        Owner,
        on_delete=models.PROTECT,
        related_name="charge_orders",
        verbose_name="Tutor",
        db_column="dueno_id",
    )
    consultation = models.OneToOneField(
        Consultation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="charge_order",
        verbose_name="Consulta origen",
        db_column="consulta_id",
    )
    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="charge_orders",
        verbose_name="Cita origen",
        db_column="cita_id",
    )
    status = models.CharField(
        "Estado",
        max_length=15,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
        db_column="estado",
    )
    notes = models.CharField("Notas para caja", max_length=255, blank=True, db_column="notas")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_charge_orders",
        verbose_name="Enviado por",
        db_column="creado_por_id",
    )
    created_at = models.DateTimeField("Fecha de envío", auto_now_add=True, db_column="fecha_creacion")
    updated_at = models.DateTimeField("Última actualización", auto_now=True, db_column="fecha_actualizacion")

    class Meta:
        db_table = "clinica_orden_cobro"
        verbose_name = "Orden de Cobro Clínica"
        verbose_name_plural = "Órdenes de Cobro Clínicas"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Orden #{self.pk} - {self.pet.name} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if self.owner_id is None and self.pet_id is not None:
            self.owner_id = self.pet.owner_id
        super().save(*args, **kwargs)

    @property
    def estimated_total(self) -> Decimal:
        total = Decimal("0.00")
        for item in self.items.all():
            total += item.line_total
        return total


class ChargeOrderItem(models.Model):
    order = models.ForeignKey(
        ChargeOrder,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="Orden de cobro",
        db_column="orden_id",
    )
    catalog_item = models.ForeignKey(
        CatalogItem,
        on_delete=models.PROTECT,
        related_name="charge_order_items",
        verbose_name="Ítem de catálogo",
        db_column="articulo_catalogo_id",
    )
    description = models.CharField("Descripción", max_length=160, db_column="descripcion")
    quantity = models.DecimalField("Cantidad", max_digits=10, decimal_places=3, default=Decimal("1.000"), db_column="cantidad")
    unit_price = models.DecimalField("Precio unitario ($)", max_digits=10, decimal_places=2, db_column="precio_unitario")
    is_already_dispensed = models.BooleanField("Ya aplicado en consultorio", default=False, db_column="ya_aplicado")

    class Meta:
        db_table = "clinica_detalle_orden_cobro"
        verbose_name = "Detalle de Orden de Cobro"
        verbose_name_plural = "Detalles de Orden de Cobro"

    def __str__(self) -> str:
        return f"{self.description} x {self.quantity}"

    @property
    def line_total(self) -> Decimal:
        return (self.quantity * self.unit_price).quantize(Decimal("0.01"))


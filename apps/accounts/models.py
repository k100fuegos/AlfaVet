from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrador / Dueño"
        VET = "VET", "Veterinario"
        CASHIER = "CASHIER", "Recepción / Cajero"

    role = models.CharField(
        "Rol operativo",
        max_length=20,
        choices=Role.choices,
        default=Role.CASHIER,
        db_column="rol",
    )
    phone = models.CharField("Teléfono", max_length=30, blank=True, db_column="telefono")

    class Meta:
        db_table = "cuentas_usuario"
        verbose_name = "Usuario"
        verbose_name_plural = "Usuarios"
        ordering = ["username"]

    @property
    def is_admin_role(self) -> bool:
        return self.is_superuser or self.role == self.Role.ADMIN

    @property
    def is_vet_role(self) -> bool:
        return self.role == self.Role.VET

    @property
    def is_cashier_role(self) -> bool:
        return self.role == self.Role.CASHIER

    def get_display_name(self) -> str:
        full_name = self.get_full_name().strip()
        return full_name or self.username


class ClinicConfig(models.Model):
    class TaxMode(models.TextChoices):
        INCLUDED = "INCLUDED", "IVA incluido en precio (Consumidor Final)"
        EXCLUDED = "EXCLUDED", "IVA sumado al subtotal"

    class TicketFormat(models.TextChoices):
        MM80 = "80MM", "Térmico 80mm"
        MM58 = "58MM", "Térmico 58mm"
        LETTER = "LETTER", "Carta / Media Carta"

    clinic_name = models.CharField(
        "Nombre de la clínica",
        max_length=150,
        default="AlfaVet Clínica Veterinaria",
        db_column="nombre_clinica",
    )
    legal_name = models.CharField("Razón social", max_length=180, blank=True, db_column="razon_social")
    nit = models.CharField("NIT", max_length=30, blank=True, db_column="nit")
    nrc = models.CharField("NRC", max_length=30, blank=True, db_column="nrc")
    phone = models.CharField("Teléfono", max_length=40, blank=True, db_column="telefono")
    address = models.CharField("Dirección física", max_length=255, blank=True, db_column="direccion")
    logo = models.ImageField("Logo", upload_to="clinic/", blank=True, null=True, db_column="logo")

    currency_symbol = models.CharField(
        "Símbolo de moneda",
        max_length=10,
        default=getattr(settings, "CLINIC_CURRENCY_SYMBOL", "$"),
        db_column="simbolo_moneda",
    )
    tax_rate = models.DecimalField(
        "Tasa IVA (%)",
        max_digits=5,
        decimal_places=2,
        default=Decimal(str(getattr(settings, "CLINIC_TAX_RATE", "13.00"))),
        db_column="tasa_iva",
    )
    tax_mode = models.CharField(
        "Modo de cálculo de impuesto",
        max_length=15,
        choices=TaxMode.choices,
        default=TaxMode.INCLUDED,
        db_column="modo_iva",
    )

    ticket_format = models.CharField(
        "Formato de ticket",
        max_length=15,
        choices=TicketFormat.choices,
        default=TicketFormat.MM80,
        db_column="formato_ticket",
    )
    ticket_footer = models.CharField(
        "Pie de ticket",
        max_length=255,
        default="¡Gracias por confiar en el cuidado de su mascota!",
        blank=True,
        db_column="pie_ticket",
    )

    local_network_url = models.CharField(
        "Dirección local del sistema",
        max_length=180,
        default="http://127.0.0.1:8000",
        help_text="Dirección local principal (ej. http://127.0.0.1:8000 o IP local si se comparte en red).",
        db_column="url_red_local",
    )
    backup_local_path = models.CharField(
        "Ruta local de respaldos",
        max_length=255,
        default=getattr(settings, "BACKUP_LOCAL_DIR", r"C:\Backups_AlfaVet"),
        help_text="Carpeta local, memoria USB o carpeta sincronizada de Drive/OneDrive.",
        db_column="ruta_respaldo_local",
    )

    whatsapp_appointment_template = models.TextField(
        "Plantilla WhatsApp (Citas)",
        default="Hola {owner_name}, le recordamos la cita de {pet_name} en {clinic_name} el {date_time}. ¡Le esperamos!",
        db_column="plantilla_whatsapp_cita",
    )
    whatsapp_vaccine_template = models.TextField(
        "Plantilla WhatsApp (Vacunas)",
        default="Hola {owner_name}, le recordamos que {pet_name} tiene próximo su refuerzo de {product_name} el {due_date} en {clinic_name}.",
        db_column="plantilla_whatsapp_vacuna",
    )

    updated_at = models.DateTimeField("Última actualización", auto_now=True, db_column="fecha_actualizacion")

    class Meta:
        db_table = "cuentas_configuracion_clinica"
        verbose_name = "Configuración de Clínica"
        verbose_name_plural = "Configuración de Clínica"

    def __str__(self) -> str:
        return self.clinic_name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls) -> "ClinicConfig":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class AuditLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
        verbose_name="Usuario",
        db_column="usuario_id",
    )
    action = models.CharField("Acción", max_length=50, db_column="accion")
    model_name = models.CharField("Módulo / Modelo", max_length=100, db_column="nombre_modelo")
    object_id = models.CharField("ID Objeto", max_length=64, blank=True, db_column="objeto_id")
    detail = models.TextField("Detalle", blank=True, db_column="detalle")
    ip_address = models.GenericIPAddressField("Dirección IP local", null=True, blank=True, db_column="direccion_ip")
    created_at = models.DateTimeField("Fecha y hora", auto_now_add=True, db_column="fecha_creacion")

    class Meta:
        db_table = "cuentas_auditoria"
        verbose_name = "Registro de Auditoría"
        verbose_name_plural = "Registros de Auditoría"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        actor = self.user.username if self.user else "Sistema"
        return f"[{self.created_at:%Y-%m-%d %H:%M}] {actor} - {self.action} ({self.model_name})"


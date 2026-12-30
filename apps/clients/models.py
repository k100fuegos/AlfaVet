import re
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Species(models.Model):
    name = models.CharField("Especie", max_length=60, unique=True, db_column="nombre")
    icon_class = models.CharField("Ícono Bootstrap", max_length=50, default="bi-heart-fill", db_column="clase_icono")
    is_active = models.BooleanField("Activa", default=True, db_column="activo")

    class Meta:
        db_table = "clientes_especie"
        verbose_name = "Especie"
        verbose_name_plural = "Especies"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Owner(models.Model):
    full_name = models.CharField("Nombre completo", max_length=160, db_index=True, db_column="nombre_completo")
    document_id = models.CharField(
        "DUI / NIT / Pasaporte",
        max_length=30,
        null=True,
        blank=True,
        unique=True,
        db_index=True,
        db_column="documento_identidad",
    )
    phone_whatsapp = models.CharField("Teléfono principal (WhatsApp)", max_length=30, db_index=True, db_column="telefono_whatsapp")
    secondary_phone = models.CharField("Teléfono secundario", max_length=30, blank=True, db_column="telefono_secundario")
    email = models.EmailField("Correo electrónico", blank=True, db_column="correo_electronico")
    address = models.CharField("Dirección", max_length=255, blank=True, db_column="direccion")
    notes = models.TextField("Notas administrativas", blank=True, db_column="notas")
    is_active = models.BooleanField("Activo", default=True, db_column="activo")
    created_at = models.DateTimeField("Fecha de registro", auto_now_add=True, db_column="fecha_creacion")
    updated_at = models.DateTimeField("Última actualización", auto_now=True, db_column="fecha_actualizacion")

    class Meta:
        db_table = "clientes_dueno"
        verbose_name = "Tutor / Cliente"
        verbose_name_plural = "Tutores / Clientes"
        ordering = ["full_name"]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.phone_whatsapp})"

    def save(self, *args, **kwargs):
        if self.document_id is not None:
            cleaned = self.document_id.strip()
            self.document_id = cleaned or None
        super().save(*args, **kwargs)

    @property
    def whatsapp_digits(self) -> str:
        digits = re.sub(r"\D", "", self.phone_whatsapp or "")
        if len(digits) == 8:
            return f"503{digits}"
        return digits


class Pet(models.Model):
    class Sex(models.TextChoices):
        MALE = "M", "Macho"
        FEMALE = "F", "Hembra"
        UNKNOWN = "U", "No determinado"

    class ReproductiveStatus(models.TextChoices):
        INTACT = "INTACT", "Entero"
        NEUTERED = "NEUTERED", "Esterilizado / Castrado"
        UNKNOWN = "UNKNOWN", "Desconocido"

    code = models.CharField(
        "Código de expediente",
        max_length=20,
        unique=True,
        editable=False,
        db_index=True,
        db_column="codigo",
    )
    owner = models.ForeignKey(
        Owner,
        on_delete=models.PROTECT,
        related_name="pets",
        verbose_name="Tutor / Dueño",
        db_column="dueno_id",
    )
    name = models.CharField("Nombre de la mascota", max_length=100, db_index=True, db_column="nombre")
    species = models.ForeignKey(
        Species,
        on_delete=models.PROTECT,
        related_name="pets",
        verbose_name="Especie",
        db_column="especie_id",
    )
    breed = models.CharField("Raza", max_length=100, blank=True, default="Mestizo", db_column="raza")
    sex = models.CharField("Sexo", max_length=1, choices=Sex.choices, default=Sex.UNKNOWN, db_column="sexo")
    reproductive_status = models.CharField(
        "Estado reproductivo",
        max_length=15,
        choices=ReproductiveStatus.choices,
        default=ReproductiveStatus.UNKNOWN,
        db_column="estado_reproductivo",
    )
    birth_date = models.DateField("Fecha de nacimiento", null=True, blank=True, db_column="fecha_nacimiento")
    estimated_age_notes = models.CharField(
        "Edad aproximada (si no hay fecha)",
        max_length=100,
        blank=True,
        db_column="edad_aproximada",
    )
    color_markings = models.CharField("Color / Señas particulares", max_length=120, blank=True, db_column="color_senas")
    microchip = models.CharField("Microchip / Identificación", max_length=60, blank=True, db_index=True, db_column="microchip")
    current_weight_kg = models.DecimalField(
        "Peso actual (kg)",
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        db_column="peso_actual_kg",
    )
    photo = models.ImageField("Fotografía", upload_to="pets/", blank=True, null=True, db_column="foto")
    is_deceased = models.BooleanField("Fallecido", default=False, db_column="fallecido")
    is_active = models.BooleanField("Activo", default=True, db_column="activo")
    notes = models.TextField("Observaciones generales", blank=True, db_column="notas")
    created_at = models.DateTimeField("Fecha de registro", auto_now_add=True, db_column="fecha_creacion")
    updated_at = models.DateTimeField("Última actualización", auto_now=True, db_column="fecha_actualizacion")

    class Meta:
        db_table = "clientes_mascota"
        verbose_name = "Mascota"
        verbose_name_plural = "Mascotas"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.code} - {self.name} ({self.owner.full_name})"

    def save(self, *args, **kwargs):
        is_new = self.pk is None and not self.code
        if is_new:
            self.code = f"TMP-{uuid.uuid4().hex[:12].upper()}"
        super().save(*args, **kwargs)
        if is_new:
            final_code = f"PET-{self.pk:04d}"
            type(self).objects.filter(pk=self.pk).update(code=final_code)
            self.code = final_code

    @property
    def age_display(self) -> str:
        if not self.birth_date:
            return self.estimated_age_notes or "Sin dato"

        today = timezone.localdate()
        if self.birth_date > today:
            return "Fecha futura"

        years = today.year - self.birth_date.year
        months = today.month - self.birth_date.month
        if today.day < self.birth_date.day:
            months -= 1
        if months < 0:
            years -= 1
            months += 12

        if years > 0 and months > 0:
            return f"{years} {'año' if years == 1 else 'años'}, {months} {'mes' if months == 1 else 'meses'}"
        if years > 0:
            return f"{years} {'año' if years == 1 else 'años'}"
        if months > 0:
            return f"{months} {'mes' if months == 1 else 'meses'}"
        days = (today - self.birth_date).days
        return f"{days} {'día' if days == 1 else 'días'}"

    @property
    def active_alerts(self):
        return self.alerts.filter(is_active=True)


class PetAlert(models.Model):
    class Severity(models.TextChoices):
        DANGER = "DANGER", "Crítica (Rojo)"
        WARNING = "WARNING", "Precaución (Amarillo)"
        INFO = "INFO", "Informativa (Azul)"

    pet = models.ForeignKey(
        Pet,
        on_delete=models.CASCADE,
        related_name="alerts",
        verbose_name="Mascota",
        db_column="mascota_id",
    )
    severity = models.CharField(
        "Severidad",
        max_length=15,
        choices=Severity.choices,
        default=Severity.DANGER,
        db_column="severidad",
    )
    label = models.CharField(
        "Etiqueta de alerta",
        max_length=120,
        help_text="Ej. Muerde / Agresivo, Alérgico a Penicilina, Cardiópata",
        db_column="etiqueta",
    )
    notes = models.CharField("Detalle / Indicaciones", max_length=255, blank=True, db_column="notas")
    is_active = models.BooleanField("Activa", default=True, db_column="activa")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pet_alerts_created",
        verbose_name="Registrado por",
        db_column="creado_por_id",
    )
    created_at = models.DateTimeField("Fecha de registro", auto_now_add=True, db_column="fecha_creacion")

    class Meta:
        db_table = "clientes_alerta_mascota"
        verbose_name = "Alerta de Mascota"
        verbose_name_plural = "Alertas de Mascotas"
        ordering = ["-is_active", "-created_at"]

    def __str__(self) -> str:
        return f"[{self.get_severity_display()}] {self.pet.name}: {self.label}"


from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.clients.models import Pet


class Appointment(models.Model):
    class AppointmentType(models.TextChoices):
        CONSULTATION = "CONSULTATION", "Consulta Médica"
        VACCINATION = "VACCINATION", "Vacunación / Desparasitación"
        SURGERY = "SURGERY", "Cirugía / Procedimiento"
        GROOMING = "GROOMING", "Peluquería y Baño"
        FOLLOW_UP = "FOLLOW_UP", "Control / Seguimiento"
        EMERGENCY = "EMERGENCY", "Urgencia"

    class Status(models.TextChoices):
        SCHEDULED = "SCHEDULED", "Programada"
        WAITING = "WAITING", "En Sala de Espera"
        IN_PROGRESS = "IN_PROGRESS", "En Atención"
        TO_BILL = "TO_BILL", "Por Cobrar (POS)"
        COMPLETED = "COMPLETED", "Finalizada"
        CANCELLED = "CANCELLED", "Cancelada"
        NO_SHOW = "NO_SHOW", "No Asistió"

    TYPE_COLORS = {
        AppointmentType.CONSULTATION: "#0f766e",
        AppointmentType.VACCINATION: "#2563eb",
        AppointmentType.SURGERY: "#7c3aed",
        AppointmentType.GROOMING: "#db2777",
        AppointmentType.FOLLOW_UP: "#0d9488",
        AppointmentType.EMERGENCY: "#dc2626",
    }

    STATUS_BADGE_CLASSES = {
        Status.SCHEDULED: "bg-primary",
        Status.WAITING: "bg-warning text-dark",
        Status.IN_PROGRESS: "bg-info text-dark",
        Status.TO_BILL: "bg-orange text-dark border border-warning",
        Status.COMPLETED: "bg-success",
        Status.CANCELLED: "bg-secondary",
        Status.NO_SHOW: "bg-dark",
    }

    pet = models.ForeignKey(
        Pet,
        on_delete=models.PROTECT,
        related_name="appointments",
        verbose_name="Mascota",
        db_column="mascota_id",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_appointments",
        verbose_name="Profesional asignado",
        db_column="asignado_a_id",
    )
    appointment_type = models.CharField(
        "Tipo de cita / servicio",
        max_length=20,
        choices=AppointmentType.choices,
        default=AppointmentType.CONSULTATION,
        db_index=True,
        db_column="tipo_cita",
    )
    start_datetime = models.DateTimeField("Inicio", db_index=True, db_column="fecha_hora_inicio")
    end_datetime = models.DateTimeField("Fin estimado", db_column="fecha_hora_fin")
    status = models.CharField(
        "Estado",
        max_length=20,
        choices=Status.choices,
        default=Status.SCHEDULED,
        db_index=True,
        db_column="estado",
    )
    is_walk_in = models.BooleanField("Ingreso sin cita (Walk-in)", default=False, db_column="sin_cita")
    reason = models.CharField("Motivo / Servicio solicitado", max_length=200, db_column="motivo")
    notes = models.TextField("Observaciones", blank=True, db_column="notas")

    checked_in_at = models.DateTimeField("Hora check-in", null=True, blank=True, db_column="hora_llegada")
    started_at = models.DateTimeField("Hora inicio atención", null=True, blank=True, db_column="hora_inicio_atencion")
    completed_at = models.DateTimeField("Hora finalización", null=True, blank=True, db_column="hora_finalizacion")
    reminder_sent = models.BooleanField("Recordatorio enviado", default=False, db_column="recordatorio_enviado")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_appointments",
        verbose_name="Registrado por",
        db_column="creado_por_id",
    )
    created_at = models.DateTimeField("Fecha de creación", auto_now_add=True, db_column="fecha_creacion")
    updated_at = models.DateTimeField("Última actualización", auto_now=True, db_column="fecha_actualizacion")

    class Meta:
        db_table = "citas_cita"
        verbose_name = "Cita"
        verbose_name_plural = "Citas"
        ordering = ["start_datetime"]

    def __str__(self) -> str:
        return f"{self.pet.name} - {self.get_appointment_type_display()} ({self.start_datetime:%d/%m %H:%M})"

    def clean(self):
        super().clean()
        if self.start_datetime and self.end_datetime and self.end_datetime <= self.start_datetime:
            raise ValidationError({"end_datetime": "La hora de fin debe ser posterior a la hora de inicio."})

    @property
    def type_color(self) -> str:
        return self.TYPE_COLORS.get(self.appointment_type, "#0f766e")

    @property
    def status_badge_class(self) -> str:
        return self.STATUS_BADGE_CLASSES.get(self.status, "bg-secondary")

    @property
    def is_grooming(self) -> bool:
        return self.appointment_type == self.AppointmentType.GROOMING


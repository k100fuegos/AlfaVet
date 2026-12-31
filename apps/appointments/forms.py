from django import forms

from apps.accounts.models import User
from apps.clients.models import Pet

from .models import Appointment
from .services import find_schedule_conflicts


class AppointmentForm(forms.ModelForm):
    allow_overlap = forms.BooleanField(
        label="Permitir sobrecupo / empalme de horario",
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    class Meta:
        model = Appointment
        fields = [
            "pet",
            "appointment_type",
            "assigned_to",
            "start_datetime",
            "end_datetime",
            "reason",
            "notes",
        ]
        widgets = {
            "pet": forms.Select(attrs={"class": "form-select"}),
            "appointment_type": forms.Select(attrs={"class": "form-select"}),
            "assigned_to": forms.Select(attrs={"class": "form-select"}),
            "start_datetime": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "end_datetime": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "reason": forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej. Consulta general, vacuna séxtuple, baño..."}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pet"].queryset = (
            Pet.objects.filter(is_active=True, owner__is_active=True)
            .select_related("owner", "species")
            .order_by("name")
        )
        self.fields["assigned_to"].queryset = User.objects.filter(is_active=True).order_by("first_name", "username")
        self.fields["assigned_to"].required = False
        self.fields["start_datetime"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]
        self.fields["end_datetime"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]

    def clean(self):
        cleaned = super().clean()
        start_dt = cleaned.get("start_datetime")
        end_dt = cleaned.get("end_datetime")
        assigned_to = cleaned.get("assigned_to")
        appt_type = cleaned.get("appointment_type")
        allow_overlap = cleaned.get("allow_overlap")

        if start_dt and end_dt and end_dt <= start_dt:
            self.add_error("end_datetime", "La hora de fin debe ser posterior a la hora de inicio.")
            return cleaned

        if (
            start_dt
            and end_dt
            and assigned_to
            and not allow_overlap
            and appt_type != Appointment.AppointmentType.EMERGENCY
        ):
            conflicts = find_schedule_conflicts(
                start_dt,
                end_dt,
                assigned_to=assigned_to,
                exclude_pk=self.instance.pk if self.instance.pk else None,
            )
            if conflicts.exists():
                first = conflicts.first()
                raise forms.ValidationError(
                    f"El profesional ya tiene otra cita programada en ese horario ({first.pet.name} a las {first.start_datetime:%H:%M}). Marca 'Permitir sobrecupo' si deseas agendarla igual."
                )
        return cleaned


class WalkInAppointmentForm(forms.ModelForm):
    class Meta:
        model = Appointment
        fields = ["pet", "appointment_type", "assigned_to", "reason", "notes"]
        widgets = {
            "pet": forms.Select(attrs={"class": "form-select"}),
            "appointment_type": forms.Select(attrs={"class": "form-select"}),
            "assigned_to": forms.Select(attrs={"class": "form-select"}),
            "reason": forms.TextInput(attrs={"class": "form-control", "placeholder": "Motivo de llegada sin cita o servicio requerido"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pet"].queryset = (
            Pet.objects.filter(is_active=True, owner__is_active=True)
            .select_related("owner", "species")
            .order_by("name")
        )
        self.fields["assigned_to"].queryset = User.objects.filter(is_active=True).order_by("first_name", "username")
        self.fields["assigned_to"].required = False


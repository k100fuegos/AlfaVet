from django import forms

from .models import Owner, Pet, PetAlert, Species


class OwnerForm(forms.ModelForm):
    class Meta:
        model = Owner
        fields = [
            "full_name",
            "document_id",
            "phone_whatsapp",
            "secondary_phone",
            "email",
            "address",
            "notes",
        ]
        widgets = {
            "full_name": forms.TextInput(attrs={"class": "form-control", "placeholder": "Nombre y apellidos del tutor"}),
            "document_id": forms.TextInput(attrs={"class": "form-control", "placeholder": "00000000-0 (opcional)"}),
            "phone_whatsapp": forms.TextInput(attrs={"class": "form-control", "placeholder": "7000-0000"}),
            "secondary_phone": forms.TextInput(attrs={"class": "form-control", "placeholder": "Teléfono alternativo (opcional)"}),
            "email": forms.EmailInput(attrs={"class": "form-control", "placeholder": "correo@ejemplo.com (opcional)"}),
            "address": forms.TextInput(attrs={"class": "form-control", "placeholder": "Colonia, calle, referencia"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2, "placeholder": "Observaciones administrativas"}),
        }

    def clean_document_id(self):
        value = self.cleaned_data.get("document_id")
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class PetForm(forms.ModelForm):
    class Meta:
        model = Pet
        fields = [
            "owner",
            "name",
            "species",
            "breed",
            "sex",
            "reproductive_status",
            "birth_date",
            "estimated_age_notes",
            "color_markings",
            "microchip",
            "current_weight_kg",
            "photo",
            "is_deceased",
            "notes",
        ]
        widgets = {
            "owner": forms.Select(attrs={"class": "form-select"}),
            "name": forms.TextInput(attrs={"class": "form-control", "placeholder": "Nombre de la mascota"}),
            "species": forms.Select(attrs={"class": "form-select"}),
            "breed": forms.TextInput(attrs={"class": "form-control", "placeholder": "Mestizo, Golden Retriever, Siamés..."}),
            "sex": forms.Select(attrs={"class": "form-select"}),
            "reproductive_status": forms.Select(attrs={"class": "form-select"}),
            "birth_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
            "estimated_age_notes": forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej. Aprox. 2 años"}),
            "color_markings": forms.TextInput(attrs={"class": "form-control", "placeholder": "Blanco con manchas café"}),
            "microchip": forms.TextInput(attrs={"class": "form-control", "placeholder": "Número de chip o placa"}),
            "current_weight_kg": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0", "placeholder": "0.00"}),
            "photo": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "is_deceased": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, fixed_owner=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["species"].queryset = Species.objects.filter(is_active=True).order_by("name")
        self.fields["owner"].queryset = Owner.objects.filter(is_active=True).order_by("full_name")
        if fixed_owner is not None:
            self.fields["owner"].initial = fixed_owner
            self.fields["owner"].widget = forms.HiddenInput()


class PetAlertForm(forms.ModelForm):
    class Meta:
        model = PetAlert
        fields = ["severity", "label", "notes"]
        widgets = {
            "severity": forms.Select(attrs={"class": "form-select form-select-sm"}),
            "label": forms.TextInput(attrs={"class": "form-control form-control-sm", "placeholder": "Ej. Muerde / Alérgico a Penicilina"}),
            "notes": forms.TextInput(attrs={"class": "form-control form-control-sm", "placeholder": "Detalle rápido (opcional)"}),
        }


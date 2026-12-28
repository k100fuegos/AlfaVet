from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import ClinicConfig, User


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        label="Usuario",
        widget=forms.TextInput(
            attrs={
                "class": "form-control form-control-lg",
                "placeholder": "Nombre de usuario",
                "autofocus": True,
            }
        ),
    )
    password = forms.CharField(
        label="Contraseña",
        widget=forms.PasswordInput(
            attrs={
                "class": "form-control form-control-lg",
                "placeholder": "Contraseña",
            }
        ),
    )


class ClinicConfigForm(forms.ModelForm):
    class Meta:
        model = ClinicConfig
        fields = [
            "clinic_name",
            "legal_name",
            "nit",
            "nrc",
            "phone",
            "address",
            "logo",
            "currency_symbol",
            "tax_rate",
            "tax_mode",
            "ticket_format",
            "ticket_footer",
            "local_network_url",
            "backup_local_path",
            "whatsapp_appointment_template",
            "whatsapp_vaccine_template",
        ]
        widgets = {
            "clinic_name": forms.TextInput(attrs={"class": "form-control"}),
            "legal_name": forms.TextInput(attrs={"class": "form-control"}),
            "nit": forms.TextInput(attrs={"class": "form-control", "placeholder": "0614-xxxxxx-xxx-x"}),
            "nrc": forms.TextInput(attrs={"class": "form-control", "placeholder": "xxxxxx-x"}),
            "phone": forms.TextInput(attrs={"class": "form-control", "placeholder": "+503 0000-0000"}),
            "address": forms.TextInput(attrs={"class": "form-control"}),
            "logo": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "currency_symbol": forms.TextInput(attrs={"class": "form-control"}),
            "tax_rate": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "tax_mode": forms.Select(attrs={"class": "form-select"}),
            "ticket_format": forms.Select(attrs={"class": "form-select"}),
            "ticket_footer": forms.TextInput(attrs={"class": "form-control"}),
            "local_network_url": forms.TextInput(attrs={"class": "form-control", "placeholder": "http://127.0.0.1:8000"}),
            "backup_local_path": forms.TextInput(attrs={"class": "form-control", "placeholder": r"C:\Backups_AlfaVet"}),
            "whatsapp_appointment_template": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "whatsapp_vaccine_template": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }


class StaffUserCreateForm(UserCreationForm):
    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "phone",
            "role",
            "is_active",
        ]
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "role": forms.Select(attrs={"class": "form-select"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].widget.attrs.update({"class": "form-control"})
        self.fields["password2"].widget.attrs.update({"class": "form-control"})


class StaffUserUpdateForm(forms.ModelForm):
    new_password = forms.CharField(
        label="Nueva contraseña (opcional)",
        required=False,
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "Dejar vacío para mantener actual"}),
    )

    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "phone",
            "role",
            "is_active",
        ]
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "role": forms.Select(attrs={"class": "form-select"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def save(self, commit=True):
        user = super().save(commit=False)
        raw_password = self.cleaned_data.get("new_password")
        if raw_password:
            user.set_password(raw_password)
        if commit:
            user.save()
        return user


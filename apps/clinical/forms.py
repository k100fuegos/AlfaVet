from django import forms

from apps.inventory.models import CatalogItem

from .models import ClinicalAttachment, Consultation, PreventiveRecord


class ConsultationForm(forms.ModelForm):
    class Meta:
        model = Consultation
        fields = [
            "weight_kg",
            "temperature_c",
            "heart_rate",
            "respiratory_rate",
            "body_condition",
            "subjective",
            "objective",
            "assessment",
            "plan_internal",
            "prescription_text",
            "next_control_date",
        ]
        widgets = {
            "weight_kg": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0", "placeholder": "0.00"}),
            "temperature_c": forms.NumberInput(attrs={"class": "form-control", "step": "0.1", "min": "30", "max": "45", "placeholder": "38.5"}),
            "heart_rate": forms.NumberInput(attrs={"class": "form-control", "min": "0", "placeholder": "lpm"}),
            "respiratory_rate": forms.NumberInput(attrs={"class": "form-control", "min": "0", "placeholder": "rpm"}),
            "body_condition": forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej. 3/5 Ideal"}),
            "subjective": forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Motivo de consulta, síntomas reportados por el tutor, dieta..."}),
            "objective": forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Hallazgos del examen físico, mucosas, auscultación, palpación..."}),
            "assessment": forms.Textarea(attrs={"class": "form-control", "rows": 2, "placeholder": "Diagnóstico presuntivo o definitivo"}),
            "plan_internal": forms.Textarea(attrs={"class": "form-control", "rows": 2, "placeholder": "Procedimientos e inyectables internos (NO aparece en receta impresa)"}),
            "prescription_text": forms.Textarea(attrs={"class": "form-control", "rows": 4, "placeholder": "Medicamento, dosis, frecuencia y cuidados en casa (se imprime en la Receta Médica)"}),
            "next_control_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
        }


class PreventiveRecordForm(forms.ModelForm):
    class Meta:
        model = PreventiveRecord
        fields = [
            "record_type",
            "catalog_item",
            "product_name",
            "batch_number",
            "dose",
            "weight_at_application",
            "applied_date",
            "next_due_date",
            "notes",
        ]
        widgets = {
            "record_type": forms.Select(attrs={"class": "form-select"}),
            "catalog_item": forms.Select(attrs={"class": "form-select"}),
            "product_name": forms.TextInput(attrs={"class": "form-control", "placeholder": "Nombre de vacuna o desparasitante (se autocompleta si eliges producto)"}),
            "batch_number": forms.TextInput(attrs={"class": "form-control", "placeholder": "Lote"}),
            "dose": forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej. 1 mL SC / 1 tableta"}),
            "weight_at_application": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "applied_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
            "next_due_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
            "notes": forms.TextInput(attrs={"class": "form-control", "placeholder": "Observaciones (opcional)"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["catalog_item"].queryset = CatalogItem.objects.filter(
            is_active=True,
            item_type=CatalogItem.ItemType.PRODUCT,
        ).order_by("name")
        self.fields["catalog_item"].required = False

    def clean(self):
        cleaned = super().clean()
        cat_item = cleaned.get("catalog_item")
        product_name = (cleaned.get("product_name") or "").strip()
        if not cat_item and not product_name:
            self.add_error("product_name", "Indica el nombre de la vacuna/producto o selecciónalo del catálogo.")
        return cleaned


class ClinicalAttachmentForm(forms.ModelForm):
    class Meta:
        model = ClinicalAttachment
        fields = ["title", "file"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control form-control-sm", "placeholder": "Ej. Hemograma, Rx Tórax, Foto evolución"}),
            "file": forms.ClearableFileInput(attrs={"class": "form-control form-control-sm"}),
        }


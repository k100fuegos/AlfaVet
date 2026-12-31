from decimal import Decimal

from django import forms

from .models import CatalogItem, Category, StockMovement


class CatalogItemForm(forms.ModelForm):
    class Meta:
        model = CatalogItem
        fields = [
            "item_type",
            "sku_barcode",
            "name",
            "category",
            "description",
            "unit_label",
            "allow_fractional",
            "cost_price",
            "sale_price",
            "is_tax_exempt",
            "stock_quantity",
            "min_stock",
            "batch_number",
            "expiration_date",
        ]
        widgets = {
            "item_type": forms.Select(attrs={"class": "form-select"}),
            "sku_barcode": forms.TextInput(attrs={"class": "form-control", "placeholder": "Escanea código o escribe SKU (opcional)"}),
            "name": forms.TextInput(attrs={"class": "form-control", "placeholder": "Nombre comercial del producto o servicio"}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "unit_label": forms.TextInput(attrs={"class": "form-control", "placeholder": "Unidad, kg, Tableta, Servicio..."}),
            "allow_fractional": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "cost_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "sale_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "is_tax_exempt": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "stock_quantity": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0"}),
            "min_stock": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0"}),
            "batch_number": forms.TextInput(attrs={"class": "form-control", "placeholder": "Lote farmacéutico (opcional)"}),
            "expiration_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, is_edit: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.is_edit = is_edit
        self.fields["category"].queryset = Category.objects.filter(is_active=True)
        if is_edit:
            self.fields["stock_quantity"].label = "Stock actual (solo lectura; usar Kardex)"
            self.fields["stock_quantity"].disabled = True
        else:
            self.fields["stock_quantity"].label = "Stock inicial"

    def clean_sku_barcode(self):
        value = self.cleaned_data.get("sku_barcode")
        if value is None:
            return None
        return value.strip() or None

    def clean(self):
        cleaned = super().clean()
        item_type = cleaned.get("item_type")
        cost_price = cleaned.get("cost_price") or Decimal("0.00")
        sale_price = cleaned.get("sale_price") or Decimal("0.00")
        if cost_price < 0:
            self.add_error("cost_price", "El costo no puede ser negativo.")
        if sale_price < 0:
            self.add_error("sale_price", "El precio de venta no puede ser negativo.")
        if item_type == CatalogItem.ItemType.SERVICE:
            cleaned["allow_fractional"] = False
            if not self.is_edit:
                cleaned["stock_quantity"] = Decimal("0.000")
            cleaned["min_stock"] = Decimal("0.000")
            cleaned["batch_number"] = ""
            cleaned["expiration_date"] = None
        return cleaned


class ManualStockMovementForm(forms.Form):
    MANUAL_CHOICES = [
        (StockMovement.MovementType.PURCHASE_IN, "Ingreso / Compra (+)"),
        (StockMovement.MovementType.ADJUSTMENT_IN, "Ajuste Positivo (+)"),
        (StockMovement.MovementType.ADJUSTMENT_OUT, "Ajuste Negativo / Merma (-)"),
        (StockMovement.MovementType.EXPIRED_LOSS, "Baja por Caducidad (-)"),
    ]

    movement_type = forms.ChoiceField(
        label="Tipo de movimiento",
        choices=MANUAL_CHOICES,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    quantity = forms.DecimalField(
        label="Cantidad",
        max_digits=10,
        decimal_places=3,
        min_value=Decimal("0.001"),
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0.001"}),
    )
    unit_cost = forms.DecimalField(
        label="Costo unitario ($)",
        max_digits=10,
        decimal_places=2,
        required=False,
        min_value=Decimal("0.00"),
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
    )
    batch_number = forms.CharField(
        label="Lote (opcional en compra)",
        max_length=60,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    expiration_date = forms.DateField(
        label="Vencimiento (opcional en compra)",
        required=False,
        widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
    )
    reference = forms.CharField(
        label="Documento / Factura ref.",
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej. FAC-00123"}),
    )
    reason = forms.CharField(
        label="Motivo / Observación",
        max_length=255,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Obligatorio en ajustes y bajas por caducidad"}),
    )

    def clean(self):
        cleaned = super().clean()
        m_type = cleaned.get("movement_type")
        reason = (cleaned.get("reason") or "").strip()
        if m_type != StockMovement.MovementType.PURCHASE_IN and not reason:
            self.add_error("reason", "El motivo es obligatorio para ajustes y bajas por caducidad.")
        return cleaned


class CatalogImportForm(forms.Form):
    excel_file = forms.FileField(
        label="Archivo Excel (.xlsx)",
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".xlsx"}),
    )

    def clean_excel_file(self):
        f = self.cleaned_data["excel_file"]
        if not f.name.lower().endswith(".xlsx"):
            raise forms.ValidationError("Solo se admiten archivos Excel con extensión .xlsx.")
        return f


from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO

import openpyxl
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.accounts.audit import log_audit

from .models import CatalogItem, Category, StockMovement


class StockError(ValueError):
    """Error de validación o integridad en operaciones de inventario/Kardex."""


@transaction.atomic
def adjust_stock(
    item_id: int,
    quantity_delta: Decimal,
    movement_type: str,
    user=None,
    reason: str = "",
    reference: str = "",
    unit_cost: Decimal | None = None,
    batch_number: str = "",
    expiration_date: date | None = None,
    allow_negative: bool = False,
    request=None,
) -> StockMovement:
    item = CatalogItem.objects.select_for_update().get(pk=item_id)

    if not item.is_product:
        raise StockError(f"'{item.name}' es un servicio y no maneja movimientos de stock.")

    delta = Decimal(str(quantity_delta))
    if delta == Decimal("0"):
        raise StockError("La cantidad del movimiento debe ser distinta de cero.")

    if not item.allow_fractional and delta % Decimal("1") != Decimal("0"):
        raise StockError(
            f"'{item.name}' no permite cantidades fraccionadas o decimales ({delta})."
        )

    previous_stock = item.stock_quantity
    new_stock = previous_stock + delta

    if new_stock < Decimal("0") and not allow_negative:
        raise StockError(
            f"Stock insuficiente para '{item.name}'. Disponible: {previous_stock}, requerido: {abs(delta)}."
        )

    item.stock_quantity = new_stock
    update_fields = ["stock_quantity", "updated_at"]

    if movement_type == StockMovement.MovementType.PURCHASE_IN:
        if unit_cost is not None:
            item.cost_price = Decimal(str(unit_cost))
            update_fields.append("cost_price")
        if batch_number:
            item.batch_number = batch_number.strip()
            update_fields.append("batch_number")
        if expiration_date is not None:
            item.expiration_date = expiration_date
            update_fields.append("expiration_date")

    item.save(update_fields=update_fields)

    movement = StockMovement.objects.create(
        item=item,
        movement_type=movement_type,
        quantity=delta,
        previous_stock=previous_stock,
        new_stock=new_stock,
        unit_cost=unit_cost if unit_cost is not None else item.cost_price,
        batch_number=batch_number or item.batch_number,
        expiration_date=expiration_date or item.expiration_date,
        reason=reason.strip(),
        reference=reference.strip(),
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )

    manual_types = {
        StockMovement.MovementType.PURCHASE_IN,
        StockMovement.MovementType.ADJUSTMENT_IN,
        StockMovement.MovementType.ADJUSTMENT_OUT,
        StockMovement.MovementType.EXPIRED_LOSS,
    }
    if movement_type in manual_types:
        actor = request if request is not None else user
        log_audit(
            actor,
            action=f"STOCK_{movement_type}",
            model_name="CatalogItem",
            object_id=item.pk,
            detail=(
                f"{item.name}: {delta:+} {item.unit_label} "
                f"(Stock: {previous_stock} -> {new_stock}). Motivo: {reason or 'Sin especificar'}"
            ),
        )

    return movement


def get_inventory_alerts() -> dict:
    today = timezone.localdate()
    limit_30 = today + timedelta(days=30)
    limit_60 = today + timedelta(days=60)

    active_products = CatalogItem.objects.filter(
        is_active=True,
        item_type=CatalogItem.ItemType.PRODUCT,
    ).select_related("category")

    low_stock_items = list(
        active_products.filter(
            min_stock__gt=Decimal("0"),
            stock_quantity__lte=F("min_stock"),
        ).order_by("stock_quantity", "name")
    )

    expired_items = list(
        active_products.filter(
            expiration_date__isnull=False,
            expiration_date__lt=today,
        ).order_by("expiration_date", "name")
    )

    expiring_30_items = list(
        active_products.filter(
            expiration_date__gte=today,
            expiration_date__lte=limit_30,
        ).order_by("expiration_date", "name")
    )

    expiring_60_items = list(
        active_products.filter(
            expiration_date__gt=limit_30,
            expiration_date__lte=limit_60,
        ).order_by("expiration_date", "name")
    )

    return {
        "low_stock_items": low_stock_items,
        "expired_items": expired_items,
        "expiring_30_items": expiring_30_items,
        "expiring_60_items": expiring_60_items,
        "total_expiry_alerts": len(expired_items) + len(expiring_30_items) + len(expiring_60_items),
        "total_low_stock": len(low_stock_items),
    }


EXCEL_HEADERS = [
    "Tipo (PRODUCT/SERVICE)",
    "SKU / Codigo Barras",
    "Nombre",
    "Categoria",
    "Unidad",
    "Granel (SI/NO)",
    "Costo ($)",
    "Precio Venta ($)",
    "Exento IVA (SI/NO)",
    "Stock Inicial",
    "Stock Minimo",
    "Lote",
    "Vencimiento (YYYY-MM-DD)",
]


def generate_excel_template_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Catalogo_AlfaVet"
    ws.append(EXCEL_HEADERS)
    ws.append([
        "PRODUCT",
        "744100100001",
        "Concentrado Adulto Premium (Granel)",
        "Alimentos y Snacks",
        "kg",
        "SI",
        "2.10",
        "3.50",
        "NO",
        "20.000",
        "5.000",
        "LOTE-A1",
        "2027-06-30",
    ])
    ws.append([
        "SERVICE",
        "SRV-BANO-MED",
        "Baño y Peluquería Perro Mediano",
        "Peluquería y Estética",
        "Servicio",
        "NO",
        "0.00",
        "18.00",
        "NO",
        "0",
        "0",
        "",
        "",
    ])

    output = BytesIO()
    wb.save(output)
    return output.getvalue()


def _parse_bool(val) -> bool:
    if isinstance(val, bool):
        return val
    text = str(val or "").strip().upper()
    return text in {"1", "SI", "SÍ", "YES", "TRUE", "S", "Y"}


def _parse_decimal(val, default: str = "0") -> Decimal:
    if val is None or str(val).strip() == "":
        return Decimal(default)
    try:
        return Decimal(str(val).strip().replace(",", "."))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Número inválido: '{val}'") from exc


def _parse_date(val) -> date | None:
    if val is None or str(val).strip() == "":
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    text = str(val).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Fecha inválida '{text}' (use YYYY-MM-DD)")


@transaction.atomic
def import_catalog_from_excel(uploaded_file, user, request=None) -> dict:
    wb = openpyxl.load_workbook(uploaded_file, data_only=True)
    ws = wb.active

    created_count = 0
    updated_count = 0
    errors: list[str] = []

    for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if not row or all(cell is None or str(cell).strip() == "" for cell in row):
            continue

        padded = list(row) + [None] * max(0, len(EXCEL_HEADERS) - len(row))
        raw_type, raw_sku, raw_name, raw_cat, raw_unit, raw_frac, raw_cost, raw_sale, raw_exempt, raw_stock, raw_min, raw_batch, raw_exp = padded[:13]

        try:
            name = str(raw_name or "").strip()
            if not name:
                raise ValueError("El nombre es obligatorio.")

            item_type_str = str(raw_type or "PRODUCT").strip().upper()
            if item_type_str in {"SERVICIO", "SERVICE"}:
                item_type = CatalogItem.ItemType.SERVICE
            elif item_type_str in {"PRODUCTO", "PRODUCT"}:
                item_type = CatalogItem.ItemType.PRODUCT
            else:
                raise ValueError(f"Tipo inválido '{raw_type}' (use PRODUCT o SERVICE).")

            cat_name = str(raw_cat or ("Consultas Médicas" if item_type == CatalogItem.ItemType.SERVICE else "Alimentos y Snacks")).strip()
            category, _ = Category.objects.get_or_create(
                name=cat_name,
                defaults={"is_service_category": item_type == CatalogItem.ItemType.SERVICE},
            )

            sku = str(raw_sku).strip() if raw_sku is not None and str(raw_sku).strip() else None
            unit_label = str(raw_unit or ("Servicio" if item_type == CatalogItem.ItemType.SERVICE else "Unidad")).strip()
            allow_fractional = _parse_bool(raw_frac) if item_type == CatalogItem.ItemType.PRODUCT else False
            cost_price = _parse_decimal(raw_cost, "0.00")
            sale_price = _parse_decimal(raw_sale, "0.00")
            is_tax_exempt = _parse_bool(raw_exempt)
            initial_stock = _parse_decimal(raw_stock, "0.000") if item_type == CatalogItem.ItemType.PRODUCT else Decimal("0.000")
            min_stock = _parse_decimal(raw_min, "0.000") if item_type == CatalogItem.ItemType.PRODUCT else Decimal("0.000")
            batch_number = str(raw_batch or "").strip()
            expiration_date = _parse_date(raw_exp) if item_type == CatalogItem.ItemType.PRODUCT else None

            existing = None
            if sku:
                existing = CatalogItem.objects.filter(sku_barcode=sku).first()
            if existing is None:
                existing = CatalogItem.objects.filter(name__iexact=name).first()

            if existing is None:
                item = CatalogItem.objects.create(
                    item_type=item_type,
                    sku_barcode=sku,
                    name=name,
                    category=category,
                    unit_label=unit_label,
                    allow_fractional=allow_fractional,
                    cost_price=cost_price,
                    sale_price=sale_price,
                    is_tax_exempt=is_tax_exempt,
                    stock_quantity=Decimal("0.000"),
                    min_stock=min_stock,
                    batch_number=batch_number,
                    expiration_date=expiration_date,
                )
                created_count += 1
                if item.is_product and initial_stock > Decimal("0"):
                    adjust_stock(
                        item_id=item.pk,
                        quantity_delta=initial_stock,
                        movement_type=StockMovement.MovementType.PURCHASE_IN,
                        user=user,
                        reason="Carga masiva Excel",
                        reference="IMPORT-XLSX",
                        unit_cost=cost_price,
                        batch_number=batch_number,
                        expiration_date=expiration_date,
                        request=request,
                    )
            else:
                existing.item_type = item_type
                if sku:
                    existing.sku_barcode = sku
                existing.name = name
                existing.category = category
                existing.unit_label = unit_label
                existing.allow_fractional = allow_fractional
                existing.cost_price = cost_price
                existing.sale_price = sale_price
                existing.is_tax_exempt = is_tax_exempt
                existing.min_stock = min_stock
                if batch_number:
                    existing.batch_number = batch_number
                if expiration_date is not None:
                    existing.expiration_date = expiration_date
                existing.save()
                updated_count += 1
        except Exception as exc:
            errors.append(f"Fila {row_idx}: {exc}")

    log_audit(
        request if request is not None else user,
        action="IMPORT_CATALOG_EXCEL",
        model_name="CatalogItem",
        detail=f"Importación Excel: {created_count} creados, {updated_count} actualizados, {len(errors)} errores.",
    )
    return {
        "created": created_count,
        "updated": updated_count,
        "errors": errors,
    }


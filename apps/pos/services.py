from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from apps.accounts.audit import log_audit
from apps.accounts.models import ClinicConfig
from apps.appointments.models import Appointment
from apps.appointments.services import transition_appointment_status
from apps.clinical.models import ChargeOrder
from apps.inventory.models import CatalogItem, StockMovement
from apps.inventory.services import StockError, adjust_stock

from .models import CashMovement, CashRegisterSession, Sale, SaleItem, SalePayment


class POSError(ValueError):
    """Error de validación en operaciones de Punto de Venta y Caja."""


def _q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculate_el_salvador_totals(
    lines: list[dict],
    tax_rate: Decimal,
    tax_mode: str,
    global_discount: Decimal = Decimal("0.00"),
) -> dict:
    if not lines:
        raise POSError("El carrito está vacío.")

    rate = Decimal(str(tax_rate or "0.00"))
    discount_g = _q2(Decimal(str(global_discount or "0.00")))
    if discount_g < Decimal("0.00"):
        raise POSError("El descuento global no puede ser negativo.")

    exempt_raw = Decimal("0.00")
    taxable_raw = Decimal("0.00")
    line_discounts = Decimal("0.00")

    for line in lines:
        lt = Decimal(str(line["line_total"]))
        ld = Decimal(str(line.get("discount", "0.00")))
        line_discounts += ld
        if line.get("is_tax_exempt"):
            exempt_raw += lt
        else:
            taxable_raw += lt

    gross_before_global = exempt_raw + taxable_raw
    if discount_g > gross_before_global:
        raise POSError("El descuento global no puede superar el monto de la venta.")

    if discount_g > Decimal("0.00") and gross_before_global > Decimal("0.00"):
        taxable_share = _q2(discount_g * (taxable_raw / gross_before_global))
        exempt_share = discount_g - taxable_share
        taxable_after_disc = taxable_raw - taxable_share
        exempt_after_disc = exempt_raw - exempt_share
    else:
        taxable_after_disc = taxable_raw
        exempt_after_disc = exempt_raw

    if tax_mode == ClinicConfig.TaxMode.INCLUDED:
        divisor = Decimal("1.00") + (rate / Decimal("100.00"))
        taxable_net = _q2(taxable_after_disc / divisor) if divisor > 0 else taxable_after_disc
        tax_total = _q2(taxable_after_disc - taxable_net)
        subtotal = _q2(exempt_after_disc + taxable_net)
        total = _q2(subtotal + tax_total)
    else:
        taxable_net = _q2(taxable_after_disc)
        tax_total = _q2(taxable_net * (rate / Decimal("100.00")))
        subtotal = _q2(exempt_after_disc + taxable_net)
        total = _q2(subtotal + tax_total)

    return {
        "exempt_subtotal": _q2(exempt_after_disc),
        "taxable_subtotal": taxable_net,
        "subtotal": subtotal,
        "discount_total": _q2(line_discounts + discount_g),
        "tax_total": tax_total,
        "total": total,
    }


def get_open_cash_session() -> CashRegisterSession | None:
    return CashRegisterSession.objects.filter(status=CashRegisterSession.Status.OPEN).order_by("-opened_at").first()


@transaction.atomic
def open_cash_session(user, opening_amount: Decimal, request=None) -> CashRegisterSession:
    if get_open_cash_session() is not None:
        raise POSError("Ya existe una sesión de caja abierta. Ciérrala antes de abrir una nueva.")

    amount = _q2(Decimal(str(opening_amount or "0.00")))
    if amount < Decimal("0.00"):
        raise POSError("El monto de apertura no puede ser negativo.")

    session = CashRegisterSession.objects.create(
        opened_by=user,
        opening_amount=amount,
        expected_cash=amount,
        status=CashRegisterSession.Status.OPEN,
    )
    log_audit(
        request if request is not None else user,
        action="OPEN_CASH_SESSION",
        model_name="CashRegisterSession",
        object_id=session.pk,
        detail=f"Apertura de caja #{session.pk} con monto inicial ${amount}",
    )
    return session


@transaction.atomic
def register_cash_movement(
    session: CashRegisterSession,
    movement_type: str,
    amount: Decimal,
    reason: str,
    user,
    request=None,
) -> CashMovement:
    locked = CashRegisterSession.objects.select_for_update().get(pk=session.pk)
    if locked.status != CashRegisterSession.Status.OPEN:
        raise POSError("La sesión de caja ya está cerrada.")

    amt = _q2(Decimal(str(amount)))
    if amt <= Decimal("0.00"):
        raise POSError("El monto del movimiento debe ser mayor a cero.")
    if not reason.strip():
        raise POSError("Debes indicar un motivo para el movimiento de caja.")

    mov = CashMovement.objects.create(
        session=locked,
        movement_type=movement_type,
        amount=amt,
        reason=reason.strip(),
        created_by=user,
    )
    log_audit(
        request if request is not None else user,
        action=f"CASH_{movement_type}",
        model_name="CashMovement",
        object_id=mov.pk,
        detail=f"Caja #{locked.pk}: {mov.get_movement_type_display()} ${amt} ({mov.reason})",
    )
    return mov


@transaction.atomic
def close_cash_session(
    session: CashRegisterSession,
    user,
    counted_cash: Decimal,
    closing_notes: str = "",
    request=None,
) -> CashRegisterSession:
    locked = CashRegisterSession.objects.select_for_update().get(pk=session.pk)
    if locked.status != CashRegisterSession.Status.OPEN:
        raise POSError("Esta sesión de caja ya fue cerrada.")

    counted = _q2(Decimal(str(counted_cash)))
    if counted < Decimal("0.00"):
        raise POSError("El efectivo contado no puede ser negativo.")

    summary = locked.calculate_summary()
    expected = summary["expected_cash"]
    diff = _q2(counted - expected)

    locked.closed_by = user
    locked.closed_at = timezone.now()
    locked.expected_cash = expected
    locked.counted_cash = counted
    locked.difference = diff
    locked.status = CashRegisterSession.Status.CLOSED
    locked.closing_notes = closing_notes.strip()
    locked.save()

    log_audit(
        request if request is not None else user,
        action="CLOSE_CASH_SESSION",
        model_name="CashRegisterSession",
        object_id=locked.pk,
        detail=f"Cierre Caja #{locked.pk}: esperado=${expected}, contado=${counted}, diferencia=${diff}",
    )
    return locked


@transaction.atomic
def complete_sale(
    user,
    items_data: list[dict],
    payments_data: list[dict],
    owner=None,
    charge_order_id: int | None = None,
    global_discount: Decimal = Decimal("0.00"),
    notes: str = "",
    request=None,
) -> Sale:
    session = (
        CashRegisterSession.objects.select_for_update()
        .filter(status=CashRegisterSession.Status.OPEN)
        .order_by("-opened_at")
        .first()
    )
    if session is None:
        raise POSError("No hay ninguna caja abierta. Realiza la apertura de caja antes de cobrar.")

    charge_order = None
    if charge_order_id:
        charge_order = ChargeOrder.objects.select_for_update().select_related("pet__owner", "appointment").filter(
            pk=charge_order_id
        ).first()
        if charge_order is None:
            raise POSError("La orden clínica seleccionada no existe.")
        if charge_order.status != ChargeOrder.Status.PENDING:
            raise POSError("La orden clínica seleccionada ya fue cobrada o anulada.")
        if owner is None:
            owner = charge_order.owner

    if not items_data:
        raise POSError("Agrega al menos un producto o servicio al carrito.")

    config = ClinicConfig.get_solo()
    prepared_lines: list[dict] = []

    for entry in items_data:
        item_id = entry.get("catalog_item_id")
        if not item_id:
            raise POSError("Cada línea del carrito requiere un ítem válido.")
        catalog_item = CatalogItem.objects.filter(pk=item_id, is_active=True).first()
        if catalog_item is None:
            raise POSError(f"El ítem #{item_id} no existe o está inactivo.")

        try:
            qty = Decimal(str(entry.get("quantity", "1")))
        except (InvalidOperation, ValueError) as exc:
            raise POSError(f"Cantidad inválida para '{catalog_item.name}'.") from exc

        if qty <= Decimal("0"):
            raise POSError(f"La cantidad de '{catalog_item.name}' debe ser mayor a cero.")
        if catalog_item.is_product and not catalog_item.allow_fractional and qty % Decimal("1") != Decimal("0"):
            raise POSError(f"'{catalog_item.name}' no admite venta fraccionada/decimal.")

        raw_price = entry.get("unit_price")
        unit_price = _q2(Decimal(str(raw_price))) if raw_price not in (None, "") else catalog_item.sale_price
        if unit_price < Decimal("0"):
            raise POSError(f"El precio de '{catalog_item.name}' no puede ser negativo.")

        line_discount = _q2(Decimal(str(entry.get("discount") or "0.00")))
        if line_discount < Decimal("0"):
            raise POSError("El descuento por línea no puede ser negativo.")

        gross_line = _q2(qty * unit_price)
        if line_discount > gross_line:
            raise POSError(f"El descuento en '{catalog_item.name}' excede su subtotal.")

        line_total = _q2(gross_line - line_discount)
        prepared_lines.append(
            {
                "catalog_item": catalog_item,
                "description": (entry.get("description") or catalog_item.name).strip(),
                "quantity": qty,
                "unit_price": unit_price,
                "discount": line_discount,
                "is_tax_exempt": catalog_item.is_tax_exempt,
                "line_total": line_total,
            }
        )

    totals = calculate_el_salvador_totals(
        prepared_lines,
        tax_rate=config.tax_rate,
        tax_mode=config.tax_mode,
        global_discount=global_discount,
    )
    grand_total = totals["total"]

    if not payments_data:
        raise POSError("Debes registrar al menos un método de pago.")

    non_cash_sum = Decimal("0.00")
    cash_tendered = Decimal("0.00")
    parsed_payments = []

    for pay in payments_data:
        method = pay.get("method")
        if method not in SalePayment.Method.values:
            raise POSError(f"Método de pago inválido: {method}")
        try:
            tendered = _q2(Decimal(str(pay.get("amount", "0"))))
        except (InvalidOperation, ValueError) as exc:
            raise POSError("Monto de pago inválido.") from exc

        if tendered <= Decimal("0.00"):
            raise POSError("Cada monto de pago debe ser mayor a cero.")

        ref = str(pay.get("reference") or "").strip()
        if method == SalePayment.Method.CASH:
            cash_tendered += tendered
        else:
            non_cash_sum += tendered
        parsed_payments.append({"method": method, "tendered": tendered, "reference": ref})

    if non_cash_sum > grand_total:
        raise POSError("La suma de pagos electrónicos (Tarjeta/Transferencia/QR) no puede exceder el total de la venta.")

    total_received = _q2(non_cash_sum + cash_tendered)
    if total_received < grand_total:
        raise POSError(f"Monto pagado insuficiente (${total_received}). Total a cobrar: ${grand_total}.")

    change_due = _q2(total_received - grand_total)
    customer_name = owner.full_name if owner else "Cliente de Mostrador"

    sale = Sale.objects.create(
        session=session,
        owner=owner,
        charge_order=charge_order,
        customer_name_snapshot=customer_name,
        tax_rate_snapshot=config.tax_rate,
        tax_mode_snapshot=config.tax_mode,
        exempt_subtotal=totals["exempt_subtotal"],
        taxable_subtotal=totals["taxable_subtotal"],
        subtotal=totals["subtotal"],
        discount_total=totals["discount_total"],
        tax_total=totals["tax_total"],
        total=grand_total,
        total_received=total_received,
        change_due=change_due,
        notes=notes.strip(),
        created_by=user,
    )

    sale_items_to_create = []
    for line in prepared_lines:
        cat_item = line["catalog_item"]
        sale_items_to_create.append(
            SaleItem(
                sale=sale,
                catalog_item=cat_item,
                description_snapshot=line["description"],
                unit_label_snapshot=cat_item.unit_label,
                quantity=line["quantity"],
                unit_price=line["unit_price"],
                cost_snapshot=cat_item.cost_price,
                discount=line["discount"],
                is_tax_exempt=line["is_tax_exempt"],
                line_total=line["line_total"],
            )
        )
        if cat_item.is_product:
            try:
                adjust_stock(
                    item_id=cat_item.pk,
                    quantity_delta=-line["quantity"],
                    movement_type=StockMovement.MovementType.SALE_OUT,
                    user=user,
                    reason=f"Venta POS {sale.sale_number}",
                    reference=sale.sale_number,
                    request=request,
                )
            except StockError as exc:
                raise POSError(str(exc)) from exc

    SaleItem.objects.bulk_create(sale_items_to_create)

    remaining_cash_needed = _q2(grand_total - non_cash_sum)
    remaining_change = change_due
    payments_to_create = []
    for p in parsed_payments:
        if p["method"] == SalePayment.Method.CASH:
            applied = min(p["tendered"], remaining_cash_needed)
            remaining_cash_needed = _q2(remaining_cash_needed - applied)
            change_here = min(remaining_change, _q2(p["tendered"] - applied))
            remaining_change = _q2(remaining_change - change_here)
            payments_to_create.append(
                SalePayment(
                    sale=sale,
                    method=p["method"],
                    amount=applied,
                    tendered_amount=p["tendered"],
                    change_amount=change_here,
                    reference=p["reference"],
                )
            )
        else:
            payments_to_create.append(
                SalePayment(
                    sale=sale,
                    method=p["method"],
                    amount=p["tendered"],
                    tendered_amount=p["tendered"],
                    change_amount=Decimal("0.00"),
                    reference=p["reference"],
                )
            )
    SalePayment.objects.bulk_create(payments_to_create)

    if charge_order is not None:
        charge_order.status = ChargeOrder.Status.PAID
        charge_order.save(update_fields=["status", "updated_at"])
        if charge_order.appointment and charge_order.appointment.status not in {
            Appointment.Status.COMPLETED,
            Appointment.Status.CANCELLED,
            Appointment.Status.NO_SHOW,
        }:
            transition_appointment_status(
                charge_order.appointment,
                Appointment.Status.COMPLETED,
                user=user,
                request=request,
            )

    log_audit(
        request if request is not None else user,
        action="COMPLETE_SALE",
        model_name="Sale",
        object_id=sale.pk,
        detail=f"Venta {sale.sale_number} cobrada por ${sale.total} ({customer_name})",
    )
    return sale


@transaction.atomic
def void_sale(sale: Sale, user, reason: str, request=None) -> Sale:
    locked = Sale.objects.select_for_update().select_related("charge_order").get(pk=sale.pk)
    if locked.status == Sale.Status.VOIDED:
        raise POSError("Esta venta ya se encuentra anulada.")
    if not reason.strip():
        raise POSError("El motivo de anulación es obligatorio.")

    for line in locked.items.select_related("catalog_item"):
        if line.catalog_item.is_product:
            adjust_stock(
                item_id=line.catalog_item_id,
                quantity_delta=line.quantity,
                movement_type=StockMovement.MovementType.VOID_RETURN,
                user=user,
                reason=f"Anulación {locked.sale_number}: {reason.strip()}",
                reference=locked.sale_number,
                request=request,
            )

    locked.status = Sale.Status.VOIDED
    locked.voided_by = user
    locked.voided_at = timezone.now()
    locked.void_reason = reason.strip()
    locked.save(update_fields=["status", "voided_by", "voided_at", "void_reason"])

    if locked.charge_order and locked.charge_order.status == ChargeOrder.Status.PAID:
        locked.charge_order.status = ChargeOrder.Status.PENDING
        locked.charge_order.save(update_fields=["status", "updated_at"])

    log_audit(
        request if request is not None else user,
        action="VOID_SALE",
        model_name="Sale",
        object_id=locked.pk,
        detail=f"Anulada venta {locked.sale_number} (${locked.total}). Motivo: {locked.void_reason}",
    )
    return locked


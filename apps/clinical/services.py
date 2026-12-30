from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.accounts.audit import log_audit
from apps.appointments.models import Appointment
from apps.appointments.services import transition_appointment_status
from apps.inventory.models import CatalogItem

from .models import ChargeOrder, ChargeOrderItem, Consultation


class ChargeOrderError(ValueError):
    """Error al construir o actualizar una orden pendiente de cobro hacia POS."""


def _validate_and_populate_order_items(order: ChargeOrder, items_data: list[dict]) -> None:
    if not items_data:
        raise ChargeOrderError("Debes agregar al menos un servicio o producto para enviar a caja.")

    prepared: list[ChargeOrderItem] = []
    for entry in items_data:
        item_id = entry.get("catalog_item_id")
        if not item_id:
            raise ChargeOrderError("Cada línea debe seleccionar un ítem válido del catálogo.")

        catalog_item = CatalogItem.objects.filter(pk=item_id, is_active=True).first()
        if catalog_item is None:
            raise ChargeOrderError(f"El ítem de catálogo #{item_id} no existe o está inactivo.")

        try:
            qty = Decimal(str(entry.get("quantity", "1")))
        except (InvalidOperation, ValueError) as exc:
            raise ChargeOrderError(f"Cantidad inválida para '{catalog_item.name}'.") from exc

        if qty <= Decimal("0"):
            raise ChargeOrderError(f"La cantidad de '{catalog_item.name}' debe ser mayor a cero.")

        if catalog_item.is_product and not catalog_item.allow_fractional and qty % Decimal("1") != Decimal("0"):
            raise ChargeOrderError(f"'{catalog_item.name}' no admite cantidades fraccionadas.")

        raw_price = entry.get("unit_price")
        if raw_price is None or str(raw_price).strip() == "":
            unit_price = catalog_item.sale_price
        else:
            try:
                unit_price = Decimal(str(raw_price))
            except (InvalidOperation, ValueError) as exc:
                raise ChargeOrderError(f"Precio inválido para '{catalog_item.name}'.") from exc

        if unit_price < Decimal("0"):
            raise ChargeOrderError(f"El precio de '{catalog_item.name}' no puede ser negativo.")

        description = (entry.get("description") or catalog_item.name).strip()
        is_dispensed = bool(entry.get("is_already_dispensed", False))

        prepared.append(
            ChargeOrderItem(
                order=order,
                catalog_item=catalog_item,
                description=description,
                quantity=qty,
                unit_price=unit_price,
                is_already_dispensed=is_dispensed,
            )
        )

    order.items.all().delete()
    ChargeOrderItem.objects.bulk_create(prepared)


@transaction.atomic
def save_consultation_charge_order(
    consultation: Consultation,
    items_data: list[dict],
    user,
    notes: str = "",
    request=None,
) -> ChargeOrder:
    order = ChargeOrder.objects.filter(consultation=consultation).first()
    if order and order.status == ChargeOrder.Status.PAID:
        raise ChargeOrderError("Esta consulta ya tiene una orden cobrada en caja y no puede modificarse.")

    if order is None:
        order = ChargeOrder(
            pet=consultation.pet,
            owner=consultation.pet.owner,
            consultation=consultation,
            appointment=consultation.appointment,
            status=ChargeOrder.Status.PENDING,
            notes=notes.strip(),
            created_by=user if getattr(user, "is_authenticated", False) else None,
        )
    else:
        order.status = ChargeOrder.Status.PENDING
        order.notes = notes.strip()
        if order.appointment is None and consultation.appointment is not None:
            order.appointment = consultation.appointment

    order.save()
    _validate_and_populate_order_items(order, items_data)

    if consultation.appointment and consultation.appointment.status not in {
        Appointment.Status.COMPLETED,
        Appointment.Status.CANCELLED,
        Appointment.Status.NO_SHOW,
    }:
        transition_appointment_status(
            consultation.appointment,
            Appointment.Status.TO_BILL,
            user=user,
            request=request,
        )

    actor = request if request is not None else user
    log_audit(
        actor,
        action="SEND_CHARGE_ORDER_TO_POS",
        model_name="ChargeOrder",
        object_id=order.pk,
        detail=f"Orden #{order.pk} de consulta #{consultation.pk} ({consultation.pet.name}) enviada a POS por ${order.estimated_total}",
    )
    return order


@transaction.atomic
def create_appointment_charge_order(
    appointment: Appointment,
    items_data: list[dict],
    user,
    notes: str = "",
    request=None,
) -> ChargeOrder:
    existing_paid = appointment.charge_orders.filter(status=ChargeOrder.Status.PAID).exists()
    if existing_paid:
        raise ChargeOrderError("Esta cita ya cuenta con una orden cobrada en POS.")

    order = appointment.charge_orders.filter(status=ChargeOrder.Status.PENDING).first()
    if order is None:
        order = ChargeOrder(
            pet=appointment.pet,
            owner=appointment.pet.owner,
            appointment=appointment,
            status=ChargeOrder.Status.PENDING,
            notes=notes.strip(),
            created_by=user if getattr(user, "is_authenticated", False) else None,
        )
    else:
        order.notes = notes.strip()

    order.save()
    _validate_and_populate_order_items(order, items_data)

    if appointment.status not in {
        Appointment.Status.COMPLETED,
        Appointment.Status.CANCELLED,
        Appointment.Status.NO_SHOW,
    }:
        transition_appointment_status(
            appointment,
            Appointment.Status.TO_BILL,
            user=user,
            request=request,
        )

    actor = request if request is not None else user
    log_audit(
        actor,
        action="SEND_CHARGE_ORDER_TO_POS",
        model_name="ChargeOrder",
        object_id=order.pk,
        detail=f"Orden #{order.pk} de cita #{appointment.pk} ({appointment.pet.name}) enviada a POS por ${order.estimated_total}",
    )
    return order


def get_pet_weight_series(pet) -> dict:
    consultations = (
        pet.consultations.filter(weight_kg__isnull=False)
        .order_by("consultation_date", "id")
        .values_list("consultation_date", "weight_kg")
    )
    labels = []
    weights = []
    for dt, wt in consultations:
        labels.append(timezone.localtime(dt).strftime("%d/%m/%Y"))
        weights.append(float(wt))
    return {"labels": labels, "weights": weights}


import json
from datetime import datetime, time, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.audit import log_audit
from apps.accounts.decorators import role_required
from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.appointments.services import transition_appointment_status
from apps.clients.models import Pet
from apps.inventory.models import CatalogItem

from .forms import ClinicalAttachmentForm, ConsultationForm, PreventiveRecordForm
from .models import ChargeOrder, Consultation, PreventiveRecord
from .services import (
    ChargeOrderError,
    create_appointment_charge_order,
    save_consultation_charge_order,
)


def _parse_charge_order_post(post_data) -> list[dict]:
    item_ids = post_data.getlist("item_id")
    quantities = post_data.getlist("quantity")
    unit_prices = post_data.getlist("unit_price")
    descriptions = post_data.getlist("description")
    dispensed_flags = set(post_data.getlist("dispensed_row"))

    items_data = []
    for idx, raw_id in enumerate(item_ids):
        if not str(raw_id).strip():
            continue
        items_data.append(
            {
                "catalog_item_id": int(raw_id),
                "quantity": quantities[idx] if idx < len(quantities) else "1",
                "unit_price": unit_prices[idx] if idx < len(unit_prices) else "",
                "description": descriptions[idx] if idx < len(descriptions) else "",
                "is_already_dispensed": str(idx) in dispensed_flags,
            }
        )
    return items_data


def _catalog_items_payload_json() -> str:
    items = (
        CatalogItem.objects.filter(is_active=True)
        .select_related("category")
        .order_by("item_type", "name")
    )
    payload = [
        {
            "id": it.pk,
            "name": it.name,
            "type": it.item_type,
            "type_label": it.get_item_type_display(),
            "category": it.category.name,
            "price": str(it.sale_price),
            "unit": it.unit_label,
            "allow_fractional": it.allow_fractional,
        }
        for it in items
    ]
    return json.dumps(payload)


@login_required
def clinical_home_view(request):
    tz = timezone.get_current_timezone()
    day_start = timezone.make_aware(datetime.combine(timezone.localdate(), time.min), tz)
    day_end = day_start + timedelta(days=1)

    active_patients = (
        Appointment.objects.filter(
            start_datetime__gte=day_start,
            start_datetime__lt=day_end,
            status__in=[Appointment.Status.WAITING, Appointment.Status.IN_PROGRESS],
        )
        .exclude(appointment_type=Appointment.AppointmentType.GROOMING)
        .select_related("pet__owner", "pet__species", "assigned_to")
        .prefetch_related("pet__alerts")
        .order_by("start_datetime")
    )
    recent_consultations = (
        Consultation.objects.select_related("pet__owner", "vet")
        .order_by("-consultation_date")[:12]
    )
    pending_orders = (
        ChargeOrder.objects.filter(status=ChargeOrder.Status.PENDING)
        .select_related("pet", "owner", "created_by")
        .prefetch_related("items")[:10]
    )
    return render(
        request,
        "clinical/home.html",
        {
            "active_patients": active_patients,
            "recent_consultations": recent_consultations,
            "pending_orders": pending_orders,
        },
    )


@role_required(User.Role.ADMIN, User.Role.VET)
def consultation_create_view(request):
    appointment = None
    pet = None

    appt_id = request.GET.get("appointment") or request.POST.get("appointment_id")
    if appt_id and str(appt_id).isdigit():
        appointment = get_object_or_404(Appointment.objects.select_related("pet__owner", "pet__species"), pk=int(appt_id))
        if hasattr(appointment, "consultation"):
            return redirect("clinical:consultation_detail", pk=appointment.consultation.pk)
        pet = appointment.pet

    pet_id = request.GET.get("pet") or request.POST.get("pet_id")
    if pet is None and pet_id and str(pet_id).isdigit():
        pet = get_object_or_404(Pet.objects.select_related("owner", "species"), pk=int(pet_id))

    if pet is None:
        messages.warning(request, "Selecciona una mascota desde el directorio o sala de espera para iniciar una consulta.")
        return redirect("clients:directory")

    initial = {}
    if pet.current_weight_kg is not None:
        initial["weight_kg"] = pet.current_weight_kg
    if appointment and appointment.reason:
        initial["subjective"] = appointment.reason

    if request.method == "POST":
        form = ConsultationForm(request.POST)
        if form.is_valid():
            consultation = form.save(commit=False)
            consultation.pet = pet
            consultation.appointment = appointment
            consultation.vet = request.user
            consultation.save()

            if appointment and appointment.status in {
                Appointment.Status.SCHEDULED,
                Appointment.Status.WAITING,
            }:
                transition_appointment_status(
                    appointment,
                    Appointment.Status.IN_PROGRESS,
                    user=request.user,
                    request=request,
                )

            log_audit(
                request,
                action="CREATE_CONSULTATION",
                model_name="Consultation",
                object_id=consultation.pk,
                detail=f"Consulta SOAP #{consultation.pk} para {pet.name} ({pet.code})",
            )
            messages.success(request, f"Consulta médica #{consultation.pk} guardada para '{pet.name}'.")
            if request.POST.get("action") == "save_and_pos":
                return redirect("clinical:consultation_charge_order", pk=consultation.pk)
            return redirect("clinical:consultation_detail", pk=consultation.pk)
    else:
        form = ConsultationForm(initial=initial)

    return render(
        request,
        "clinical/consultation_form.html",
        {
            "form": form,
            "is_edit": False,
            "consultation": None,
            "pet": pet,
            "appointment": appointment,
        },
    )


@login_required
def consultation_detail_view(request, pk: int):
    consultation = get_object_or_404(
        Consultation.objects.select_related("pet__owner", "pet__species", "vet", "appointment")
        .prefetch_related("pet__alerts", "attachments", "preventive_records"),
        pk=pk,
    )
    attachment_form = ClinicalAttachmentForm()
    charge_order = getattr(consultation, "charge_order", None)
    return render(
        request,
        "clinical/consultation_detail.html",
        {
            "consultation": consultation,
            "pet": consultation.pet,
            "attachment_form": attachment_form,
            "charge_order": charge_order,
        },
    )


@role_required(User.Role.ADMIN, User.Role.VET)
def consultation_update_view(request, pk: int):
    consultation = get_object_or_404(
        Consultation.objects.select_related("pet__owner", "pet__species", "appointment"),
        pk=pk,
    )
    if request.method == "POST":
        form = ConsultationForm(request.POST, instance=consultation)
        if form.is_valid():
            updated = form.save()
            log_audit(
                request,
                action="UPDATE_CONSULTATION",
                model_name="Consultation",
                object_id=updated.pk,
                detail=f"Actualizada consulta SOAP #{updated.pk} para {updated.pet.name}",
            )
            messages.success(request, "Consulta actualizada correctamente.")
            if request.POST.get("action") == "save_and_pos":
                return redirect("clinical:consultation_charge_order", pk=updated.pk)
            return redirect("clinical:consultation_detail", pk=updated.pk)
    else:
        form = ConsultationForm(instance=consultation)

    return render(
        request,
        "clinical/consultation_form.html",
        {
            "form": form,
            "is_edit": True,
            "consultation": consultation,
            "pet": consultation.pet,
            "appointment": consultation.appointment,
        },
    )


@login_required
def prescription_print_view(request, pk: int):
    consultation = get_object_or_404(
        Consultation.objects.select_related("pet__owner", "pet__species", "vet"),
        pk=pk,
    )
    return render(
        request,
        "clinical/prescription_print.html",
        {"consultation": consultation, "pet": consultation.pet},
    )


@role_required(User.Role.ADMIN, User.Role.VET)
@require_POST
def attachment_upload_view(request, pk: int):
    consultation = get_object_or_404(Consultation, pk=pk)
    form = ClinicalAttachmentForm(request.POST, request.FILES)
    if form.is_valid():
        att = form.save(commit=False)
        att.consultation = consultation
        att.uploaded_by = request.user
        att.save()
        log_audit(
            request,
            action="UPLOAD_CLINICAL_ATTACHMENT",
            model_name="ClinicalAttachment",
            object_id=att.pk,
            detail=f"Adjunto '{att.title}' agregado a consulta #{consultation.pk}",
        )
        messages.success(request, f"Archivo '{att.title}' adjuntado a la consulta.")
    else:
        messages.error(request, "No se pudo subir el archivo. Verifica el título y el archivo seleccionado.")
    return redirect("clinical:consultation_detail", pk=consultation.pk)


@role_required(User.Role.ADMIN, User.Role.VET)
def consultation_charge_order_view(request, pk: int):
    consultation = get_object_or_404(
        Consultation.objects.select_related("pet__owner", "appointment"),
        pk=pk,
    )
    existing_order = getattr(consultation, "charge_order", None)
    if existing_order and existing_order.status == ChargeOrder.Status.PAID:
        messages.info(request, "Esta orden ya fue cobrada en caja.")
        return redirect("clinical:consultation_detail", pk=consultation.pk)

    if request.method == "POST":
        items_data = _parse_charge_order_post(request.POST)
        notes = request.POST.get("notes", "")
        try:
            order = save_consultation_charge_order(
                consultation,
                items_data=items_data,
                user=request.user,
                notes=notes,
                request=request,
            )
            messages.success(request, f"Orden #{order.pk} enviada a Caja (POS) por ${order.estimated_total}.")
            return redirect("clinical:consultation_detail", pk=consultation.pk)
        except ChargeOrderError as exc:
            messages.error(request, str(exc))

    initial_rows = []
    if existing_order:
        for line in existing_order.items.select_related("catalog_item"):
            initial_rows.append(
                {
                    "catalog_item_id": line.catalog_item_id,
                    "description": line.description,
                    "quantity": str(line.quantity),
                    "unit_price": str(line.unit_price),
                    "is_already_dispensed": line.is_already_dispensed,
                }
            )

    return render(
        request,
        "clinical/charge_order_form.html",
        {
            "pet": consultation.pet,
            "consultation": consultation,
            "appointment": consultation.appointment,
            "existing_order": existing_order,
            "initial_rows_json": json.dumps(initial_rows),
            "catalog_items_json": _catalog_items_payload_json(),
            "cancel_url": consultation.pk,
        },
    )


@login_required
def appointment_charge_order_view(request, appointment_pk: int):
    appointment = get_object_or_404(
        Appointment.objects.select_related("pet__owner"),
        pk=appointment_pk,
    )
    existing_order = appointment.charge_orders.filter(status=ChargeOrder.Status.PENDING).first()

    if request.method == "POST":
        items_data = _parse_charge_order_post(request.POST)
        notes = request.POST.get("notes", "")
        try:
            order = create_appointment_charge_order(
                appointment,
                items_data=items_data,
                user=request.user,
                notes=notes,
                request=request,
            )
            messages.success(request, f"Orden #{order.pk} enviada a Caja (POS) por ${order.estimated_total}.")
            return redirect("appointments:waiting_room")
        except ChargeOrderError as exc:
            messages.error(request, str(exc))

    initial_rows = []
    if existing_order:
        for line in existing_order.items.select_related("catalog_item"):
            initial_rows.append(
                {
                    "catalog_item_id": line.catalog_item_id,
                    "description": line.description,
                    "quantity": str(line.quantity),
                    "unit_price": str(line.unit_price),
                    "is_already_dispensed": line.is_already_dispensed,
                }
            )

    return render(
        request,
        "clinical/charge_order_form.html",
        {
            "pet": appointment.pet,
            "consultation": None,
            "appointment": appointment,
            "existing_order": existing_order,
            "initial_rows_json": json.dumps(initial_rows),
            "catalog_items_json": _catalog_items_payload_json(),
        },
    )


@role_required(User.Role.ADMIN, User.Role.VET)
def preventive_create_view(request, pet_pk: int):
    pet = get_object_or_404(Pet.objects.select_related("owner", "species"), pk=pet_pk)
    consultation = None
    cons_id = request.GET.get("consultation") or request.POST.get("consultation_id")
    if cons_id and str(cons_id).isdigit():
        consultation = get_object_or_404(Consultation, pk=int(cons_id), pet=pet)

    initial = {}
    if pet.current_weight_kg is not None:
        initial["weight_at_application"] = pet.current_weight_kg

    if request.method == "POST":
        form = PreventiveRecordForm(request.POST)
        if form.is_valid():
            rec = form.save(commit=False)
            rec.pet = pet
            rec.consultation = consultation
            rec.applied_by = request.user
            rec.save()
            log_audit(
                request,
                action="CREATE_PREVENTIVE_RECORD",
                model_name="PreventiveRecord",
                object_id=rec.pk,
                detail=f"{rec.get_record_type_display()}: '{rec.product_name}' aplicado a {pet.name} ({pet.code})",
            )
            messages.success(request, f"Registro preventivo '{rec.product_name}' agregado al carnet de {pet.name}.")
            if consultation:
                return redirect("clinical:consultation_detail", pk=consultation.pk)
            return redirect("clients:pet_detail", pk=pet.pk)
    else:
        form = PreventiveRecordForm(initial=initial)

    return render(
        request,
        "clinical/preventive_form.html",
        {"form": form, "pet": pet, "consultation": consultation},
    )


@login_required
def preventive_card_print_view(request, pet_pk: int):
    pet = get_object_or_404(Pet.objects.select_related("owner", "species"), pk=pet_pk)
    records = pet.preventive_records.select_related("applied_by").order_by("-applied_date", "-id")
    return render(
        request,
        "clinical/preventive_card_print.html",
        {"pet": pet, "records": records},
    )


@login_required
def pending_charge_orders_view(request):
    orders = (
        ChargeOrder.objects.filter(status=ChargeOrder.Status.PENDING)
        .select_related("pet__owner", "consultation", "appointment", "created_by")
        .prefetch_related("items")
        .order_by("-created_at")
    )
    return render(request, "clinical/pending_orders.html", {"orders": orders})


@role_required(User.Role.ADMIN, User.Role.VET)
@require_POST
def charge_order_cancel_view(request, pk: int):
    order = get_object_or_404(ChargeOrder, pk=pk)
    if order.status == ChargeOrder.Status.PENDING:
        order.status = ChargeOrder.Status.CANCELLED
        order.save(update_fields=["status", "updated_at"])
        log_audit(
            request,
            action="CANCEL_CHARGE_ORDER",
            model_name="ChargeOrder",
            object_id=order.pk,
            detail=f"Anulada orden pendiente #{order.pk} de {order.pet.name}",
        )
        messages.info(request, f"Orden #{order.pk} anulada.")
    else:
        messages.warning(request, "Solo se pueden anular órdenes que estén pendientes de cobro.")
    return redirect("clinical:pending_orders")


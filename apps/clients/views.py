import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.audit import log_audit
from apps.accounts.decorators import role_required
from apps.accounts.models import User
from apps.clinical.services import get_pet_weight_series

from .forms import OwnerForm, PetAlertForm, PetForm
from .models import Owner, Pet, PetAlert


@login_required
def client_directory_view(request):
    query = request.GET.get("q", "").strip()
    show_inactive = request.GET.get("show_inactive") == "1"

    owners_qs = Owner.objects.prefetch_related("pets__species", "pets__alerts")
    if not show_inactive:
        owners_qs = owners_qs.filter(is_active=True)

    if query:
        owners_qs = owners_qs.filter(
            Q(full_name__icontains=query)
            | Q(phone_whatsapp__icontains=query)
            | Q(secondary_phone__icontains=query)
            | Q(document_id__icontains=query)
            | Q(pets__name__icontains=query)
            | Q(pets__code__icontains=query)
            | Q(pets__microchip__icontains=query)
            | Q(pets__breed__icontains=query)
        ).distinct()

    paginator = Paginator(owners_qs.order_by("full_name"), 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "page_obj": page_obj,
        "query": query,
        "show_inactive": show_inactive,
    }
    if request.headers.get("HX-Request") == "true":
        return render(request, "clients/partials/directory_results.html", context)
    return render(request, "clients/directory.html", context)


@login_required
def owner_create_view(request):
    if request.method == "POST":
        form = OwnerForm(request.POST)
        if form.is_valid():
            owner = form.save()
            log_audit(
                request,
                action="CREATE_OWNER",
                model_name="Owner",
                object_id=owner.pk,
                detail=f"Registrado tutor '{owner.full_name}' ({owner.phone_whatsapp})",
            )
            messages.success(request, f"Tutor '{owner.full_name}' registrado correctamente.")
            if request.POST.get("action") == "save_and_add_pet":
                return redirect("clients:pet_create_for_owner", owner_pk=owner.pk)
            return redirect("clients:owner_detail", pk=owner.pk)
    else:
        form = OwnerForm()

    return render(
        request,
        "clients/owner_form.html",
        {"form": form, "is_edit": False, "owner": None},
    )


@login_required
def owner_detail_view(request, pk: int):
    owner = get_object_or_404(Owner, pk=pk)
    pets = owner.pets.select_related("species").prefetch_related("alerts").order_by("-is_active", "name")
    return render(
        request,
        "clients/owner_detail.html",
        {"owner": owner, "pets": pets},
    )


@login_required
def owner_update_view(request, pk: int):
    owner = get_object_or_404(Owner, pk=pk)
    if request.method == "POST":
        form = OwnerForm(request.POST, instance=owner)
        if form.is_valid():
            updated = form.save()
            log_audit(
                request,
                action="UPDATE_OWNER",
                model_name="Owner",
                object_id=updated.pk,
                detail=f"Actualizado tutor '{updated.full_name}' ({updated.phone_whatsapp})",
            )
            messages.success(request, f"Datos de '{updated.full_name}' actualizados.")
            return redirect("clients:owner_detail", pk=updated.pk)
    else:
        form = OwnerForm(instance=owner)

    return render(
        request,
        "clients/owner_form.html",
        {"form": form, "is_edit": True, "owner": owner},
    )


@role_required(User.Role.ADMIN)
@require_POST
def owner_toggle_active_view(request, pk: int):
    owner = get_object_or_404(Owner, pk=pk)
    owner.is_active = not owner.is_active
    owner.save(update_fields=["is_active", "updated_at"])
    state_label = "activado" if owner.is_active else "desactivado"
    log_audit(
        request,
        action="TOGGLE_OWNER_STATUS",
        model_name="Owner",
        object_id=owner.pk,
        detail=f"Tutor '{owner.full_name}' {state_label}.",
    )
    messages.success(request, f"Tutor '{owner.full_name}' {state_label}.")
    return redirect("clients:owner_detail", pk=owner.pk)


@login_required
def pet_create_view(request, owner_pk: int | None = None):
    fixed_owner = get_object_or_404(Owner, pk=owner_pk) if owner_pk is not None else None

    if request.method == "POST":
        form = PetForm(request.POST, request.FILES, fixed_owner=fixed_owner)
        if form.is_valid():
            pet = form.save()
            log_audit(
                request,
                action="CREATE_PET",
                model_name="Pet",
                object_id=pet.pk,
                detail=f"Registrada mascota '{pet.name}' ({pet.code}) para tutor '{pet.owner.full_name}'",
            )
            messages.success(request, f"Mascota '{pet.name}' ({pet.code}) registrada correctamente.")
            return redirect("clients:pet_detail", pk=pet.pk)
    else:
        form = PetForm(fixed_owner=fixed_owner)

    return render(
        request,
        "clients/pet_form.html",
        {"form": form, "is_edit": False, "pet": None, "fixed_owner": fixed_owner},
    )


@login_required
def pet_detail_view(request, pk: int):
    pet = get_object_or_404(
        Pet.objects.select_related("owner", "species").prefetch_related("alerts__created_by"),
        pk=pk,
    )
    alert_form = PetAlertForm()
    pet_appointments = pet.appointments.select_related("assigned_to").order_by("-start_datetime")[:20]
    consultations = (
        pet.consultations.select_related("vet", "charge_order")
        .prefetch_related("attachments")
        .order_by("-consultation_date")[:30]
    )
    preventive_records = pet.preventive_records.select_related("applied_by").order_by("-applied_date", "-id")[:30]
    weight_series = get_pet_weight_series(pet)
    return render(
        request,
        "clients/pet_detail.html",
        {
            "pet": pet,
            "alert_form": alert_form,
            "active_alerts": pet.alerts.filter(is_active=True),
            "resolved_alerts": pet.alerts.filter(is_active=False),
            "pet_appointments": pet_appointments,
            "consultations": consultations,
            "preventive_records": preventive_records,
            "weight_series_json": json.dumps(weight_series),
            "has_weight_chart": len(weight_series["weights"]) > 0,
        },
    )


@login_required
def pet_update_view(request, pk: int):
    pet = get_object_or_404(Pet, pk=pk)
    if request.method == "POST":
        form = PetForm(request.POST, request.FILES, instance=pet)
        if form.is_valid():
            updated = form.save()
            log_audit(
                request,
                action="UPDATE_PET",
                model_name="Pet",
                object_id=updated.pk,
                detail=f"Actualizada mascota '{updated.name}' ({updated.code})",
            )
            messages.success(request, f"Expediente de '{updated.name}' actualizado.")
            return redirect("clients:pet_detail", pk=updated.pk)
    else:
        form = PetForm(instance=pet)

    return render(
        request,
        "clients/pet_form.html",
        {"form": form, "is_edit": True, "pet": pet, "fixed_owner": None},
    )


@role_required(User.Role.ADMIN)
@require_POST
def pet_toggle_active_view(request, pk: int):
    pet = get_object_or_404(Pet, pk=pk)
    pet.is_active = not pet.is_active
    pet.save(update_fields=["is_active", "updated_at"])
    state_label = "activada" if pet.is_active else "desactivada"
    log_audit(
        request,
        action="TOGGLE_PET_STATUS",
        model_name="Pet",
        object_id=pet.pk,
        detail=f"Mascota '{pet.name}' ({pet.code}) {state_label}.",
    )
    messages.success(request, f"Mascota '{pet.name}' {state_label}.")
    return redirect("clients:pet_detail", pk=pet.pk)


def _render_pet_alerts_partial(request, pet: Pet, alert_form: PetAlertForm | None = None):
    return render(
        request,
        "clients/partials/pet_alerts_section.html",
        {
            "pet": pet,
            "alert_form": alert_form or PetAlertForm(),
            "active_alerts": pet.alerts.filter(is_active=True),
            "resolved_alerts": pet.alerts.filter(is_active=False),
        },
    )


@login_required
@require_POST
def pet_alert_create_view(request, pet_pk: int):
    pet = get_object_or_404(Pet, pk=pet_pk)
    form = PetAlertForm(request.POST)
    if form.is_valid():
        alert = form.save(commit=False)
        alert.pet = pet
        alert.created_by = request.user
        alert.save()
        log_audit(
            request,
            action="CREATE_PET_ALERT",
            model_name="PetAlert",
            object_id=alert.pk,
            detail=f"Alerta [{alert.severity}] '{alert.label}' para {pet.name} ({pet.code})",
        )
        if request.headers.get("HX-Request") == "true":
            return _render_pet_alerts_partial(request, pet)
        messages.success(request, "Alerta agregada al expediente.")
    elif request.headers.get("HX-Request") == "true":
        return _render_pet_alerts_partial(request, pet, alert_form=form)
    else:
        messages.error(request, "No se pudo agregar la alerta; revisa el texto ingresado.")

    return redirect("clients:pet_detail", pk=pet.pk)


@login_required
@require_POST
def pet_alert_deactivate_view(request, pk: int):
    alert = get_object_or_404(PetAlert.objects.select_related("pet"), pk=pk)
    pet = alert.pet
    if alert.is_active:
        alert.is_active = False
        alert.save(update_fields=["is_active"])
        log_audit(
            request,
            action="RESOLVE_PET_ALERT",
            model_name="PetAlert",
            object_id=alert.pk,
            detail=f"Resuelta alerta '{alert.label}' en {pet.name} ({pet.code})",
        )

    if request.headers.get("HX-Request") == "true":
        return _render_pet_alerts_partial(request, pet)
    messages.info(request, "Alerta marcada como resuelta.")
    return redirect("clients:pet_detail", pk=pet.pk)


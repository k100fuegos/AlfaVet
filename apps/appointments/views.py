from datetime import date, datetime, time, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.http import require_POST

from apps.accounts.audit import log_audit
from apps.accounts.models import User

from .forms import AppointmentForm, WalkInAppointmentForm
from .models import Appointment
from .services import transition_appointment_status


def _build_waiting_room_context(selected_date: date, area: str = "all", status_filter: str = ""):
    tz = timezone.get_current_timezone()
    day_start = timezone.make_aware(datetime.combine(selected_date, time.min), tz)
    day_end = day_start + timedelta(days=1)

    day_qs = (
        Appointment.objects.filter(start_datetime__gte=day_start, start_datetime__lt=day_end)
        .select_related("pet__owner", "pet__species", "assigned_to")
        .prefetch_related("pet__alerts")
        .order_by("start_datetime")
    )

    if area == "grooming":
        day_qs = day_qs.filter(appointment_type=Appointment.AppointmentType.GROOMING)
    elif area == "clinic":
        day_qs = day_qs.exclude(appointment_type=Appointment.AppointmentType.GROOMING)

    all_day_list = list(day_qs)
    counts = {
        "scheduled": sum(1 for a in all_day_list if a.status == Appointment.Status.SCHEDULED),
        "waiting": sum(1 for a in all_day_list if a.status == Appointment.Status.WAITING),
        "in_progress": sum(1 for a in all_day_list if a.status == Appointment.Status.IN_PROGRESS),
        "to_bill": sum(1 for a in all_day_list if a.status == Appointment.Status.TO_BILL),
        "completed": sum(1 for a in all_day_list if a.status == Appointment.Status.COMPLETED),
        "total": len(all_day_list),
    }

    if status_filter and status_filter in Appointment.Status.values:
        filtered_list = [a for a in all_day_list if a.status == status_filter]
    else:
        filtered_list = all_day_list

    return {
        "appointments": filtered_list,
        "selected_date": selected_date,
        "selected_date_str": selected_date.strftime("%Y-%m-%d"),
        "area": area,
        "status_filter": status_filter,
        "counts": counts,
        "status_choices": Appointment.Status.choices,
    }


@login_required
def waiting_room_view(request):
    raw_date = request.GET.get("date", "").strip()
    selected_date = parse_date(raw_date) or timezone.localdate()
    area = request.GET.get("area", "all").strip()
    status_filter = request.GET.get("status", "").strip()

    context = _build_waiting_room_context(selected_date, area=area, status_filter=status_filter)
    if request.headers.get("HX-Request") == "true":
        return render(request, "appointments/partials/waiting_room_board.html", context)
    return render(request, "appointments/waiting_room.html", context)


@login_required
def calendar_view(request):
    staff_users = User.objects.filter(is_active=True).order_by("first_name", "username")
    return render(
        request,
        "appointments/calendar.html",
        {
            "appointment_types": Appointment.AppointmentType.choices,
            "staff_users": staff_users,
            "type_colors": Appointment.TYPE_COLORS,
        },
    )


@login_required
def calendar_events_json_view(request):
    raw_start = request.GET.get("start", "")
    raw_end = request.GET.get("end", "")
    appt_type = request.GET.get("appointment_type", "").strip()
    assigned_to = request.GET.get("assigned_to", "").strip()

    qs = Appointment.objects.select_related("pet__owner", "assigned_to").exclude(
        status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]
    )

    if raw_start:
        dt_start = parse_datetime(raw_start) or (
            timezone.make_aware(datetime.combine(parse_date(raw_start[:10]), time.min))
            if parse_date(raw_start[:10])
            else None
        )
        if dt_start is not None:
            if timezone.is_naive(dt_start):
                dt_start = timezone.make_aware(dt_start)
            qs = qs.filter(end_datetime__gte=dt_start)

    if raw_end:
        dt_end = parse_datetime(raw_end) or (
            timezone.make_aware(datetime.combine(parse_date(raw_end[:10]), time.max))
            if parse_date(raw_end[:10])
            else None
        )
        if dt_end is not None:
            if timezone.is_naive(dt_end):
                dt_end = timezone.make_aware(dt_end)
            qs = qs.filter(start_datetime__lte=dt_end)

    if appt_type and appt_type in Appointment.AppointmentType.values:
        qs = qs.filter(appointment_type=appt_type)

    if assigned_to.isdigit():
        qs = qs.filter(assigned_to_id=int(assigned_to))

    events = []
    for appt in qs:
        events.append(
            {
                "id": appt.pk,
                "title": f"{appt.pet.name} ({appt.get_appointment_type_display()})",
                "start": timezone.localtime(appt.start_datetime).isoformat(),
                "end": timezone.localtime(appt.end_datetime).isoformat(),
                "backgroundColor": appt.type_color,
                "borderColor": appt.type_color,
                "url": reverse("appointments:detail", kwargs={"pk": appt.pk}),
                "extendedProps": {
                    "status": appt.get_status_display(),
                    "owner": appt.pet.owner.full_name,
                    "reason": appt.reason,
                },
            }
        )

    return JsonResponse(events, safe=False)


@login_required
def appointment_create_view(request):
    initial = {}
    pet_id = request.GET.get("pet", "").strip()
    if pet_id.isdigit():
        initial["pet"] = int(pet_id)

    raw_start = request.GET.get("start", "").strip()
    if raw_start:
        parsed_start = parse_datetime(raw_start)
        if parsed_start is None and len(raw_start) == 10:
            d = parse_date(raw_start)
            if d:
                parsed_start = datetime.combine(d, time(9, 0))
        if parsed_start is not None:
            initial["start_datetime"] = parsed_start.strftime("%Y-%m-%dT%H:%M")
            initial["end_datetime"] = (parsed_start + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M")

    if "start_datetime" not in initial:
        now_local = timezone.localtime(timezone.now()).replace(second=0, microsecond=0)
        initial["start_datetime"] = now_local.strftime("%Y-%m-%dT%H:%M")
        initial["end_datetime"] = (now_local + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M")

    if request.method == "POST":
        form = AppointmentForm(request.POST)
        if form.is_valid():
            appt = form.save(commit=False)
            appt.created_by = request.user
            appt.save()
            log_audit(
                request,
                action="CREATE_APPOINTMENT",
                model_name="Appointment",
                object_id=appt.pk,
                detail=f"Cita #{appt.pk} para {appt.pet.name} ({appt.get_appointment_type_display()}) el {timezone.localtime(appt.start_datetime):%d/%m/%Y %H:%M}",
            )
            messages.success(request, f"Cita agendada para '{appt.pet.name}'.")
            return redirect("appointments:waiting_room")
    else:
        form = AppointmentForm(initial=initial)

    return render(
        request,
        "appointments/appointment_form.html",
        {"form": form, "is_edit": False, "appointment": None},
    )


@login_required
def walk_in_create_view(request):
    initial = {}
    pet_id = request.GET.get("pet", "").strip()
    if pet_id.isdigit():
        initial["pet"] = int(pet_id)

    if request.method == "POST":
        form = WalkInAppointmentForm(request.POST)
        if form.is_valid():
            now = timezone.now()
            appt = form.save(commit=False)
            appt.start_datetime = now
            appt.end_datetime = now + timedelta(minutes=30)
            appt.status = Appointment.Status.WAITING
            appt.is_walk_in = True
            appt.checked_in_at = now
            appt.created_by = request.user
            appt.save()
            log_audit(
                request,
                action="CREATE_WALKIN_APPOINTMENT",
                model_name="Appointment",
                object_id=appt.pk,
                detail=f"Ingreso directo sin cita a Sala de Espera: {appt.pet.name} ({appt.get_appointment_type_display()})",
            )
            messages.success(request, f"'{appt.pet.name}' ingresado a Sala de Espera.")
            return redirect("appointments:waiting_room")
    else:
        form = WalkInAppointmentForm(initial=initial)

    return render(request, "appointments/walk_in_form.html", {"form": form})


@login_required
def appointment_detail_view(request, pk: int):
    appt = get_object_or_404(
        Appointment.objects.select_related("pet__owner", "pet__species", "assigned_to", "created_by")
        .prefetch_related("pet__alerts"),
        pk=pk,
    )
    return render(request, "appointments/appointment_detail.html", {"appointment": appt})


@login_required
def appointment_update_view(request, pk: int):
    appt = get_object_or_404(Appointment, pk=pk)
    if request.method == "POST":
        form = AppointmentForm(request.POST, instance=appt)
        if form.is_valid():
            updated = form.save()
            log_audit(
                request,
                action="UPDATE_APPOINTMENT",
                model_name="Appointment",
                object_id=updated.pk,
                detail=f"Actualizada cita #{updated.pk} para {updated.pet.name}",
            )
            messages.success(request, "Cita actualizada correctamente.")
            return redirect("appointments:detail", pk=updated.pk)
    else:
        form = AppointmentForm(instance=appt)

    return render(
        request,
        "appointments/appointment_form.html",
        {"form": form, "is_edit": True, "appointment": appt},
    )


@login_required
@require_POST
def appointment_status_view(request, pk: int):
    appt = get_object_or_404(Appointment.objects.select_related("pet"), pk=pk)
    new_status = request.POST.get("status", "").strip()
    try:
        transition_appointment_status(appt, new_status, user=request.user, request=request)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("appointments:detail", pk=appt.pk)

    if request.headers.get("HX-Request") == "true" and request.POST.get("source") == "board":
        selected_date = parse_date(request.POST.get("date", "")) or timezone.localdate()
        area = request.POST.get("area", "all")
        status_filter = request.POST.get("status_filter", "")
        context = _build_waiting_room_context(selected_date, area=area, status_filter=status_filter)
        return render(request, "appointments/partials/waiting_room_board.html", context)

    messages.success(request, f"Estado actualizado a '{appt.get_status_display()}'.")
    next_url = request.POST.get("next")
    if next_url:
        return redirect(next_url)
    return redirect("appointments:detail", pk=appt.pk)


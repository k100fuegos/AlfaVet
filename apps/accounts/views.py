from datetime import datetime, time, timedelta

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.paginator import Paginator
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.appointments.models import Appointment
from apps.clients.models import Owner, Pet, PetAlert
from apps.clinical.models import ChargeOrder, Consultation
from apps.inventory.models import CatalogItem
from apps.inventory.services import get_inventory_alerts
from apps.pos.models import Sale
from apps.pos.services import get_open_cash_session
from apps.reports.backup_service import list_local_backups
from apps.reports.services import get_pending_reminders

from .audit import log_audit
from .decorators import role_required
from .forms import ClinicConfigForm, LoginForm, StaffUserCreateForm, StaffUserUpdateForm
from .models import AuditLog, ClinicConfig, User


class AlfaVetLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


@login_required
def dashboard_view(request):
    config = ClinicConfig.get_solo()
    staff_count = User.objects.filter(is_active=True).count()
    owner_count = Owner.objects.filter(is_active=True).count()
    pet_count = Pet.objects.filter(is_active=True).count()
    active_alert_count = PetAlert.objects.filter(is_active=True, pet__is_active=True).count()
    catalog_count = CatalogItem.objects.filter(is_active=True).count()
    inv_alerts = get_inventory_alerts()
    tz = timezone.get_current_timezone()
    today_start = timezone.make_aware(datetime.combine(timezone.localdate(), time.min), tz)
    today_end = today_start + timedelta(days=1)
    today_appts = Appointment.objects.filter(start_datetime__gte=today_start, start_datetime__lt=today_end).exclude(
        status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]
    )
    today_appointments_count = today_appts.count()
    waiting_room_count = today_appts.filter(status=Appointment.Status.WAITING).count()
    pending_charge_orders_count = ChargeOrder.objects.filter(status=ChargeOrder.Status.PENDING).count()
    today_consultations_count = Consultation.objects.filter(
        consultation_date__gte=today_start,
        consultation_date__lt=today_end,
    ).count()
    today_sales_total = (
        Sale.objects.filter(
            created_at__gte=today_start,
            created_at__lt=today_end,
            status=Sale.Status.COMPLETED,
        ).aggregate(total=Sum("total"))["total"]
        or Decimal("0.00")
    )
    open_cash_session = get_open_cash_session()
    reminders_summary = get_pending_reminders(days_ahead=7)
    latest_backups = list_local_backups() if request.user.is_admin_role else []
    recent_audits = AuditLog.objects.select_related("user")[:6] if request.user.is_admin_role else []
    return render(
        request,
        "accounts/dashboard.html",
        {
            "config": config,
            "staff_count": staff_count,
            "owner_count": owner_count,
            "pet_count": pet_count,
            "active_alert_count": active_alert_count,
            "catalog_count": catalog_count,
            "inv_alerts": inv_alerts,
            "today_appointments_count": today_appointments_count,
            "waiting_room_count": waiting_room_count,
            "pending_charge_orders_count": pending_charge_orders_count,
            "today_consultations_count": today_consultations_count,
            "today_sales_total": today_sales_total,
            "open_cash_session": open_cash_session,
            "pending_reminders_count": reminders_summary["pending_count"],
            "latest_backup": latest_backups[0] if latest_backups else None,
            "recent_audits": recent_audits,
        },
    )


@role_required(User.Role.ADMIN)
def clinic_config_view(request):
    config = ClinicConfig.get_solo()
    if request.method == "POST":
        form = ClinicConfigForm(request.POST, request.FILES, instance=config)
        if form.is_valid():
            updated = form.save()
            log_audit(
                request,
                action="UPDATE_CONFIG",
                model_name="ClinicConfig",
                object_id=updated.pk,
                detail=f"Actualizada configuración de clínica: formato={updated.ticket_format}, IVA={updated.tax_rate}%, backup={updated.backup_local_path}",
            )
            messages.success(request, "Configuración de la clínica guardada correctamente.")
            return redirect("accounts:clinic_config")
    else:
        form = ClinicConfigForm(instance=config)

    return render(request, "accounts/clinic_config.html", {"form": form, "config": config})


@role_required(User.Role.ADMIN)
def user_list_view(request):
    users = User.objects.all().order_by("role", "username")
    return render(request, "accounts/user_list.html", {"users": users})


@role_required(User.Role.ADMIN)
def user_create_view(request):
    if request.method == "POST":
        form = StaffUserCreateForm(request.POST)
        if form.is_valid():
            new_user = form.save()
            log_audit(
                request,
                action="CREATE_USER",
                model_name="User",
                object_id=new_user.pk,
                detail=f"Creado usuario '{new_user.username}' con rol {new_user.get_role_display()}",
            )
            messages.success(request, f"Usuario '{new_user.username}' creado correctamente.")
            return redirect("accounts:user_list")
    else:
        form = StaffUserCreateForm()

    return render(
        request,
        "accounts/user_form.html",
        {"form": form, "is_edit": False, "target_user": None},
    )


@role_required(User.Role.ADMIN)
def user_update_view(request, pk: int):
    target_user = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        form = StaffUserUpdateForm(request.POST, instance=target_user)
        if form.is_valid():
            updated_user = form.save()
            log_audit(
                request,
                action="UPDATE_USER",
                model_name="User",
                object_id=updated_user.pk,
                detail=f"Actualizado usuario '{updated_user.username}' (rol={updated_user.role}, activo={updated_user.is_active})",
            )
            messages.success(request, f"Usuario '{updated_user.username}' actualizado.")
            return redirect("accounts:user_list")
    else:
        form = StaffUserUpdateForm(instance=target_user)

    return render(
        request,
        "accounts/user_form.html",
        {"form": form, "is_edit": True, "target_user": target_user},
    )


@role_required(User.Role.ADMIN)
@require_POST
def user_toggle_active_view(request, pk: int):
    target_user = get_object_or_404(User, pk=pk)
    if target_user == request.user:
        messages.warning(request, "No puedes desactivar tu propio usuario en sesión.")
        return redirect("accounts:user_list")

    target_user.is_active = not target_user.is_active
    target_user.save(update_fields=["is_active"])
    state_label = "activado" if target_user.is_active else "desactivado"
    log_audit(
        request,
        action="TOGGLE_USER_STATUS",
        model_name="User",
        object_id=target_user.pk,
        detail=f"Usuario '{target_user.username}' {state_label}.",
    )
    messages.success(request, f"Usuario '{target_user.username}' {state_label}.")
    return redirect("accounts:user_list")


@role_required(User.Role.ADMIN)
def audit_log_list_view(request):
    logs_qs = AuditLog.objects.select_related("user").all()
    paginator = Paginator(logs_qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(request, "accounts/audit_list.html", {"page_obj": page_obj})


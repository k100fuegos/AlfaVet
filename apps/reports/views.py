import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from apps.accounts.audit import log_audit
from apps.accounts.decorators import role_required
from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.clinical.models import PreventiveRecord

from .backup_service import (
    BackupError,
    create_local_backup,
    find_mariadb_dump_binary,
    get_backup_directory,
    list_local_backups,
)
from .services import (
    export_cash_sessions_excel_bytes,
    export_sales_excel_bytes,
    get_pending_reminders,
    get_sales_report,
)


def _parse_date_range(request):
    today = timezone.localdate()
    default_start = today.replace(day=1)
    start_date = parse_date(request.GET.get("start_date", "")) or default_start
    end_date = parse_date(request.GET.get("end_date", "")) or today
    if end_date < start_date:
        end_date = start_date
    return start_date, end_date


@login_required
def reminders_inbox_view(request):
    days_raw = request.GET.get("days", "7")
    days_ahead = int(days_raw) if days_raw.isdigit() and 1 <= int(days_raw) <= 60 else 7
    data = get_pending_reminders(days_ahead=days_ahead)
    return render(
        request,
        "reports/reminders.html",
        {
            **data,
            "days_ahead": days_ahead,
        },
    )


@login_required
def reminders_print_view(request):
    days_raw = request.GET.get("days", "7")
    days_ahead = int(days_raw) if days_raw.isdigit() and 1 <= int(days_raw) <= 60 else 7
    data = get_pending_reminders(days_ahead=days_ahead)
    return render(
        request,
        "reports/reminders_print.html",
        {
            **data,
            "days_ahead": days_ahead,
            "today": timezone.localdate(),
        },
    )


@login_required
@require_POST
def mark_reminder_sent_view(request):
    kind = request.POST.get("kind", "")
    pk = request.POST.get("pk", "")
    if not pk.isdigit():
        messages.error(request, "Identificador inválido.")
        return redirect("reports:reminders")

    if kind == "appointment":
        obj = get_object_or_404(Appointment, pk=int(pk))
        obj.reminder_sent = True
        obj.save(update_fields=["reminder_sent", "updated_at"])
        label = f"Cita #{obj.pk} ({obj.pet.name})"
    elif kind == "preventive":
        obj = get_object_or_404(PreventiveRecord, pk=int(pk))
        obj.reminder_sent = True
        obj.save(update_fields=["reminder_sent"])
        label = f"Refuerzo {obj.product_name} ({obj.pet.name})"
    else:
        messages.error(request, "Tipo de recordatorio inválido.")
        return redirect("reports:reminders")

    log_audit(
        request,
        action="MARK_REMINDER_SENT",
        model_name=kind.capitalize(),
        object_id=obj.pk,
        detail=f"Recordatorio marcado como enviado/contactado: {label}",
    )
    messages.success(request, f"Recordatorio marcado como enviado: {label}.")
    return redirect("reports:reminders")


@role_required(User.Role.ADMIN)
def financial_report_view(request):
    start_date, end_date = _parse_date_range(request)
    report = get_sales_report(start_date, end_date)
    return render(
        request,
        "reports/financial.html",
        {
            "report": report,
            "start_date_str": start_date.strftime("%Y-%m-%d"),
            "end_date_str": end_date.strftime("%Y-%m-%d"),
        },
    )


@role_required(User.Role.ADMIN)
def export_sales_excel_view(request):
    start_date, end_date = _parse_date_range(request)
    content = export_sales_excel_bytes(start_date, end_date, include_profit=True)
    response = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="alfavet_ventas_{start_date:%Y%m%d}_{end_date:%Y%m%d}.xlsx"'
    )
    return response


@role_required(User.Role.ADMIN)
def export_cash_excel_view(request):
    start_date, end_date = _parse_date_range(request)
    content = export_cash_sessions_excel_bytes(start_date, end_date)
    response = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="alfavet_caja_{start_date:%Y%m%d}_{end_date:%Y%m%d}.xlsx"'
    )
    return response


@role_required(User.Role.ADMIN)
def backups_view(request):
    backup_dir = get_backup_directory()
    dump_bin = find_mariadb_dump_binary()
    backups = list_local_backups()
    return render(
        request,
        "reports/backups.html",
        {
            "backup_dir": str(backup_dir),
            "dump_bin": dump_bin,
            "backups": backups,
        },
    )


@role_required(User.Role.ADMIN)
@require_POST
def backup_run_view(request):
    try:
        info = create_local_backup(user=request.user, request=request)
        messages.success(
            request,
            f"Respaldo local generado correctamente: {info['filename']} ({round(info['size_bytes'] / 1024, 1)} KB)",
        )
    except BackupError as exc:
        messages.error(request, str(exc))
    return redirect("reports:backups")


@role_required(User.Role.ADMIN)
def backup_download_view(request, filename: str):
    if not re.match(r"^alfavet_[\w\-]+\.sql\.zip$", filename):
        raise Http404("Archivo inválido.")

    folder = get_backup_directory().resolve()
    file_path = (folder / filename).resolve()
    if file_path.parent != folder or not file_path.is_file():
        raise Http404("Respaldo no encontrado.")

    return FileResponse(open(file_path, "rb"), as_attachment=True, filename=filename)


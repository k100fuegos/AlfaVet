from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from urllib.parse import quote

import openpyxl
from django.db.models import Sum
from django.utils import timezone

from apps.accounts.models import ClinicConfig
from apps.appointments.models import Appointment
from apps.clinical.models import PreventiveRecord
from apps.pos.models import CashRegisterSession, Sale, SaleItem, SalePayment


class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def _safe_format(template_str: str, data: dict) -> str:
    try:
        return template_str.format_map(_SafeDict(data))
    except Exception:
        return template_str


def get_pending_reminders(days_ahead: int = 7, vaccine_past_days: int = 30) -> dict:
    config = ClinicConfig.get_solo()
    today = timezone.localdate()
    tz = timezone.get_current_timezone()

    appt_start = timezone.make_aware(datetime.combine(today, time.min), tz)
    appt_end = timezone.make_aware(datetime.combine(today + timedelta(days=days_ahead), time.max), tz)

    upcoming_appts_qs = (
        Appointment.objects.filter(
            status=Appointment.Status.SCHEDULED,
            start_datetime__gte=appt_start,
            start_datetime__lte=appt_end,
            pet__is_active=True,
            pet__owner__is_active=True,
        )
        .select_related("pet__owner", "pet__species")
        .order_by("start_datetime")
    )

    appointment_reminders = []
    for appt in upcoming_appts_qs:
        owner = appt.pet.owner
        dt_local = timezone.localtime(appt.start_datetime)
        msg = _safe_format(
            config.whatsapp_appointment_template,
            {
                "owner_name": owner.full_name,
                "pet_name": appt.pet.name,
                "clinic_name": config.clinic_name,
                "date_time": dt_local.strftime("%d/%m/%Y %H:%M"),
            },
        )
        digits = owner.whatsapp_digits
        wa_url = f"https://wa.me/{digits}?text={quote(msg)}" if digits else ""
        appointment_reminders.append(
            {
                "id": appt.pk,
                "kind": "appointment",
                "pet": appt.pet,
                "owner": owner,
                "phone": owner.phone_whatsapp,
                "date_label": dt_local.strftime("%d/%m/%Y %H:%M"),
                "detail": f"{appt.get_appointment_type_display()} — {appt.reason}",
                "message": msg,
                "wa_url": wa_url,
                "reminder_sent": appt.reminder_sent,
            }
        )

    vac_min_date = today - timedelta(days=vaccine_past_days)
    vac_max_date = today + timedelta(days=days_ahead)
    preventive_qs = (
        PreventiveRecord.objects.filter(
            next_due_date__isnull=False,
            next_due_date__gte=vac_min_date,
            next_due_date__lte=vac_max_date,
            pet__is_active=True,
            pet__is_deceased=False,
            pet__owner__is_active=True,
        )
        .select_related("pet__owner", "pet__species")
        .order_by("next_due_date")
    )

    preventive_reminders = []
    for rec in preventive_qs:
        owner = rec.pet.owner
        msg = _safe_format(
            config.whatsapp_vaccine_template,
            {
                "owner_name": owner.full_name,
                "pet_name": rec.pet.name,
                "product_name": rec.product_name,
                "due_date": rec.next_due_date.strftime("%d/%m/%Y"),
                "clinic_name": config.clinic_name,
            },
        )
        digits = owner.whatsapp_digits
        wa_url = f"https://wa.me/{digits}?text={quote(msg)}" if digits else ""
        preventive_reminders.append(
            {
                "id": rec.pk,
                "kind": "preventive",
                "pet": rec.pet,
                "owner": owner,
                "phone": owner.phone_whatsapp,
                "date_label": rec.next_due_date.strftime("%d/%m/%Y"),
                "due_status": rec.due_status,
                "detail": f"{rec.get_record_type_display()}: {rec.product_name}",
                "message": msg,
                "wa_url": wa_url,
                "reminder_sent": rec.reminder_sent,
            }
        )

    pending_count = sum(1 for r in appointment_reminders if not r["reminder_sent"]) + sum(
        1 for r in preventive_reminders if not r["reminder_sent"]
    )

    return {
        "appointment_reminders": appointment_reminders,
        "preventive_reminders": preventive_reminders,
        "pending_count": pending_count,
    }


def _date_range_bounds(start_date: date, end_date: date):
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(start_date, time.min), tz)
    end_dt = timezone.make_aware(datetime.combine(end_date, time.max), tz)
    return start_dt, end_dt


def get_sales_report(start_date: date, end_date: date) -> dict:
    start_dt, end_dt = _date_range_bounds(start_date, end_date)
    all_sales = Sale.objects.filter(created_at__gte=start_dt, created_at__lte=end_dt)
    completed = all_sales.filter(status=Sale.Status.COMPLETED)
    voided_count = all_sales.filter(status=Sale.Status.VOIDED).count()

    agg = completed.aggregate(
        gross_total=Sum("total"),
        exempt_subtotal=Sum("exempt_subtotal"),
        taxable_subtotal=Sum("taxable_subtotal"),
        tax_total=Sum("tax_total"),
        discount_total=Sum("discount_total"),
    )

    sale_items_qs = SaleItem.objects.filter(sale__in=completed)
    estimated_cost = Decimal("0.00")
    for qty, cost in sale_items_qs.values_list("quantity", "cost_snapshot"):
        estimated_cost += (qty * cost).quantize(Decimal("0.01"))

    gross_total = agg["gross_total"] or Decimal("0.00")
    tax_total = agg["tax_total"] or Decimal("0.00")
    net_sales = gross_total - tax_total
    estimated_profit = net_sales - estimated_cost

    payments_qs = SalePayment.objects.filter(sale__in=completed)
    payment_totals = {}
    for code, label in SalePayment.Method.choices:
        val = payments_qs.filter(method=code).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        payment_totals[code] = {"label": label, "total": val}

    top_items = list(
        sale_items_qs.values("description_snapshot")
        .annotate(total_qty=Sum("quantity"), total_amount=Sum("line_total"))
        .order_by("-total_amount")[:10]
    )

    return {
        "start_date": start_date,
        "end_date": end_date,
        "sales_count": completed.count(),
        "voided_count": voided_count,
        "gross_total": gross_total,
        "exempt_subtotal": agg["exempt_subtotal"] or Decimal("0.00"),
        "taxable_subtotal": agg["taxable_subtotal"] or Decimal("0.00"),
        "tax_total": tax_total,
        "discount_total": agg["discount_total"] or Decimal("0.00"),
        "estimated_cost": estimated_cost,
        "estimated_profit": estimated_profit,
        "payment_totals": payment_totals,
        "top_items": top_items,
        "sales": list(completed.select_related("created_by", "owner").order_by("-created_at")[:100]),
    }


def export_sales_excel_bytes(start_date: date, end_date: date, include_profit: bool = True) -> bytes:
    start_dt, end_dt = _date_range_bounds(start_date, end_date)
    sales = (
        Sale.objects.filter(created_at__gte=start_dt, created_at__lte=end_dt)
        .select_related("created_by", "owner")
        .order_by("-created_at")
    )
    report = get_sales_report(start_date, end_date)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ventas"
    ws.append([
        "Correlativo",
        "Fecha y Hora",
        "Cliente",
        "Cajero",
        "Estado",
        "Subtotal Gravado Neto ($)",
        "Exento ($)",
        "IVA 13% ($)",
        "Descuento ($)",
        "Total ($)",
    ])

    for s in sales:
        ws.append([
            s.sale_number,
            timezone.localtime(s.created_at).strftime("%Y-%m-%d %H:%M"),
            s.customer_name_snapshot,
            s.created_by.username,
            s.get_status_display(),
            float(s.taxable_subtotal),
            float(s.exempt_subtotal),
            float(s.tax_total),
            float(s.discount_total),
            float(s.total),
        ])

    ws_sum = wb.create_sheet(title="Resumen")
    ws_sum.append(["Concepto", "Valor"])
    ws_sum.append(["Desde", start_date.strftime("%Y-%m-%d")])
    ws_sum.append(["Hasta", end_date.strftime("%Y-%m-%d")])
    ws_sum.append(["Ventas Completadas", report["sales_count"]])
    ws_sum.append(["Ventas Anuladas", report["voided_count"]])
    ws_sum.append(["Total Bruto ($)", float(report["gross_total"])])
    ws_sum.append(["IVA Recaudado ($)", float(report["tax_total"])])
    if include_profit:
        ws_sum.append(["Costo Estimado ($)", float(report["estimated_cost"])])
        ws_sum.append(["Utilidad Bruta Estimada sin IVA ($)", float(report["estimated_profit"])])

    output = BytesIO()
    wb.save(output)
    return output.getvalue()


def export_cash_sessions_excel_bytes(start_date: date, end_date: date) -> bytes:
    start_dt, end_dt = _date_range_bounds(start_date, end_date)
    sessions = (
        CashRegisterSession.objects.filter(opened_at__gte=start_dt, opened_at__lte=end_dt)
        .select_related("opened_by", "closed_by")
        .order_by("-opened_at")
    )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Cortes_Caja"
    ws.append([
        "Caja #",
        "Estado",
        "Apertura",
        "Abierta Por",
        "Monto Inicial ($)",
        "Cierre",
        "Cerrada Por",
        "Esperado ($)",
        "Contado ($)",
        "Diferencia ($)",
    ])

    for s in sessions:
        ws.append([
            s.pk,
            s.get_status_display(),
            timezone.localtime(s.opened_at).strftime("%Y-%m-%d %H:%M"),
            s.opened_by.username,
            float(s.opening_amount),
            timezone.localtime(s.closed_at).strftime("%Y-%m-%d %H:%M") if s.closed_at else "",
            s.closed_by.username if s.closed_by else "",
            float(s.expected_cash),
            float(s.counted_cash) if s.counted_cash is not None else "",
            float(s.difference) if s.difference is not None else "",
        ])

    output = BytesIO()
    wb.save(output)
    return output.getvalue()


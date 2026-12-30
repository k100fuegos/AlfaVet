import json
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.decorators import role_required
from apps.accounts.models import ClinicConfig, User
from apps.clients.models import Owner
from apps.clinical.models import ChargeOrder
from apps.inventory.models import CatalogItem

from .models import CashMovement, CashRegisterSession, Sale, SalePayment
from .services import (
    POSError,
    close_cash_session,
    complete_sale,
    get_open_cash_session,
    open_cash_session,
    register_cash_movement,
    void_sale,
)


@role_required(User.Role.ADMIN, User.Role.CASHIER)
def pos_terminal_view(request):
    open_session = get_open_cash_session()
    if open_session is None:
        return render(request, "pos/terminal.html", {"open_session": None})

    config = ClinicConfig.get_solo()
    catalog_items = (
        CatalogItem.objects.filter(is_active=True)
        .select_related("category")
        .order_by("item_type", "name")
    )
    catalog_payload = [
        {
            "id": it.pk,
            "sku": it.sku_barcode or "",
            "name": it.name,
            "type": it.item_type,
            "category": it.category.name,
            "price": str(it.sale_price),
            "stock": str(it.stock_quantity),
            "unit": it.unit_label,
            "allow_fractional": it.allow_fractional,
            "is_tax_exempt": it.is_tax_exempt,
        }
        for it in catalog_items
    ]

    pending_orders_qs = (
        ChargeOrder.objects.filter(status=ChargeOrder.Status.PENDING)
        .select_related("pet", "owner", "created_by")
        .prefetch_related("items__catalog_item")
        .order_by("-created_at")
    )
    pending_orders_payload = []
    for order in pending_orders_qs:
        pending_orders_payload.append(
            {
                "id": order.pk,
                "pet_name": order.pet.name,
                "owner_id": order.owner_id,
                "owner_name": order.owner.full_name,
                "estimated_total": str(order.estimated_total),
                "notes": order.notes,
                "items": [
                    {
                        "catalog_item_id": ln.catalog_item_id,
                        "description": ln.description,
                        "quantity": str(ln.quantity),
                        "unit_price": str(ln.unit_price),
                        "is_tax_exempt": ln.catalog_item.is_tax_exempt,
                        "allow_fractional": ln.catalog_item.allow_fractional,
                    }
                    for ln in order.items.all()
                ],
            }
        )

    owners = Owner.objects.filter(is_active=True).order_by("full_name")
    preselected_order_id = request.GET.get("order", "").strip()

    return render(
        request,
        "pos/terminal.html",
        {
            "open_session": open_session,
            "config": config,
            "owners": owners,
            "pending_orders": pending_orders_qs,
            "catalog_json": json.dumps(catalog_payload),
            "pending_orders_json": json.dumps(pending_orders_payload),
            "payment_methods": SalePayment.Method.choices,
            "preselected_order_id": preselected_order_id if preselected_order_id.isdigit() else "",
        },
    )


@role_required(User.Role.ADMIN, User.Role.CASHIER)
@require_POST
def pos_checkout_view(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"ok": False, "error": "Formato de solicitud inválido."}, status=400)

    items_data = payload.get("items") or []
    payments_data = payload.get("payments") or []
    owner_id = payload.get("owner_id")
    charge_order_id = payload.get("charge_order_id")
    global_discount = payload.get("global_discount", "0.00")
    notes = payload.get("notes", "")

    owner = None
    if owner_id:
        owner = Owner.objects.filter(pk=owner_id, is_active=True).first()
        if owner is None:
            return JsonResponse({"ok": False, "error": "Cliente seleccionado inválido."}, status=400)

    try:
        sale = complete_sale(
            user=request.user,
            items_data=items_data,
            payments_data=payments_data,
            owner=owner,
            charge_order_id=int(charge_order_id) if charge_order_id else None,
            global_discount=Decimal(str(global_discount or "0.00")),
            notes=notes,
            request=request,
        )
    except (POSError, InvalidOperation, ValueError) as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)

    return JsonResponse(
        {
            "ok": True,
            "sale_id": sale.pk,
            "sale_number": sale.sale_number,
            "total": str(sale.total),
            "change_due": str(sale.change_due),
            "ticket_url": reverse("pos:ticket_print", kwargs={"pk": sale.pk}),
            "detail_url": reverse("pos:sale_detail", kwargs={"pk": sale.pk}),
        }
    )


@role_required(User.Role.ADMIN, User.Role.CASHIER)
def cash_session_view(request):
    open_session = get_open_cash_session()
    summary = open_session.calculate_summary() if open_session else None
    movements = open_session.movements.select_related("created_by") if open_session else []
    recent_sessions = CashRegisterSession.objects.select_related("opened_by", "closed_by")[:20]

    return render(
        request,
        "pos/cash_session.html",
        {
            "open_session": open_session,
            "summary": summary,
            "movements": movements,
            "recent_sessions": recent_sessions,
            "movement_choices": CashMovement.MovementType.choices,
        },
    )


@role_required(User.Role.ADMIN, User.Role.CASHIER)
@require_POST
def cash_session_open_view(request):
    raw_amount = request.POST.get("opening_amount", "0.00")
    try:
        session = open_cash_session(request.user, Decimal(str(raw_amount or "0.00")), request=request)
        messages.success(request, f"Caja #{session.pk} abierta con ${session.opening_amount}.")
    except (POSError, InvalidOperation) as exc:
        messages.error(request, str(exc))

    next_url = request.POST.get("next") or reverse("pos:cash_session")
    return redirect(next_url)


@role_required(User.Role.ADMIN, User.Role.CASHIER)
@require_POST
def cash_movement_create_view(request):
    open_session = get_open_cash_session()
    if open_session is None:
        messages.error(request, "No hay ninguna caja abierta.")
        return redirect("pos:cash_session")

    m_type = request.POST.get("movement_type", "")
    amount = request.POST.get("amount", "0")
    reason = request.POST.get("reason", "")

    try:
        register_cash_movement(
            open_session,
            movement_type=m_type,
            amount=Decimal(str(amount)),
            reason=reason,
            user=request.user,
            request=request,
        )
        messages.success(request, "Movimiento de efectivo registrado en caja.")
    except (POSError, InvalidOperation) as exc:
        messages.error(request, str(exc))
    return redirect("pos:cash_session")


@role_required(User.Role.ADMIN, User.Role.CASHIER)
@require_POST
def cash_session_close_view(request):
    open_session = get_open_cash_session()
    if open_session is None:
        messages.error(request, "No hay ninguna caja abierta.")
        return redirect("pos:cash_session")

    counted = request.POST.get("counted_cash", "0")
    notes = request.POST.get("closing_notes", "")
    try:
        closed = close_cash_session(
            open_session,
            user=request.user,
            counted_cash=Decimal(str(counted)),
            closing_notes=notes,
            request=request,
        )
        messages.success(
            request,
            f"Caja #{closed.pk} cerrada. Esperado: ${closed.expected_cash} | Contado: ${closed.counted_cash} | Diferencia: ${closed.difference}",
        )
    except (POSError, InvalidOperation) as exc:
        messages.error(request, str(exc))
    return redirect("pos:cash_session")


@role_required(User.Role.ADMIN, User.Role.CASHIER)
def sale_list_view(request):
    query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()

    sales_qs = Sale.objects.select_related("owner", "created_by", "session").order_by("-created_at")
    if query:
        sales_qs = sales_qs.filter(
            Q(sale_number__icontains=query)
            | Q(customer_name_snapshot__icontains=query)
            | Q(owner__phone_whatsapp__icontains=query)
        )
    if status_filter in Sale.Status.values:
        sales_qs = sales_qs.filter(status=status_filter)

    paginator = Paginator(sales_qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "pos/sale_list.html",
        {
            "page_obj": page_obj,
            "query": query,
            "status_filter": status_filter,
            "status_choices": Sale.Status.choices,
        },
    )


@login_required
def sale_detail_view(request, pk: int):
    sale = get_object_or_404(
        Sale.objects.select_related("owner", "created_by", "voided_by", "session", "charge_order")
        .prefetch_related("items", "payments"),
        pk=pk,
    )
    return render(request, "pos/sale_detail.html", {"sale": sale})


@role_required(User.Role.ADMIN)
@require_POST
def sale_void_view(request, pk: int):
    sale = get_object_or_404(Sale, pk=pk)
    reason = request.POST.get("void_reason", "").strip()
    try:
        void_sale(sale, user=request.user, reason=reason, request=request)
        messages.warning(request, f"Venta {sale.sale_number} anulada y stock devuelto al Kardex.")
    except POSError as exc:
        messages.error(request, str(exc))
    return redirect("pos:sale_detail", pk=sale.pk)


@login_required
def ticket_print_view(request, pk: int):
    sale = get_object_or_404(
        Sale.objects.select_related("owner", "created_by").prefetch_related("items", "payments"),
        pk=pk,
    )
    config = ClinicConfig.get_solo()
    requested_format = request.GET.get("format", "").strip().upper()
    if requested_format in ClinicConfig.TicketFormat.values:
        ticket_format = requested_format
    else:
        ticket_format = config.ticket_format

    return render(
        request,
        "pos/ticket_print.html",
        {
            "sale": sale,
            "config": config,
            "ticket_format": ticket_format,
        },
    )


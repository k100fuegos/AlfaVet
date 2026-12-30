from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.audit import log_audit
from apps.accounts.decorators import role_required
from apps.accounts.models import User

from .forms import CatalogImportForm, CatalogItemForm, ManualStockMovementForm
from .models import CatalogItem, Category, StockMovement
from .services import (
    StockError,
    adjust_stock,
    generate_excel_template_bytes,
    get_inventory_alerts,
    import_catalog_from_excel,
)


@login_required
def catalog_list_view(request):
    query = request.GET.get("q", "").strip()
    item_type = request.GET.get("item_type", "").strip()
    category_id = request.GET.get("category", "").strip()
    alert_filter = request.GET.get("alert", "").strip()
    show_inactive = request.GET.get("show_inactive") == "1"

    items_qs = CatalogItem.objects.select_related("category")
    if not show_inactive:
        items_qs = items_qs.filter(is_active=True)

    if query:
        items_qs = items_qs.filter(
            Q(name__icontains=query)
            | Q(sku_barcode__icontains=query)
            | Q(batch_number__icontains=query)
            | Q(category__name__icontains=query)
        )

    if item_type in {CatalogItem.ItemType.PRODUCT, CatalogItem.ItemType.SERVICE}:
        items_qs = items_qs.filter(item_type=item_type)

    if category_id.isdigit():
        items_qs = items_qs.filter(category_id=int(category_id))

    today = timezone.localdate()
    if alert_filter == "low_stock":
        items_qs = items_qs.filter(
            item_type=CatalogItem.ItemType.PRODUCT,
            min_stock__gt=Decimal("0"),
            stock_quantity__lte=F("min_stock"),
        )
    elif alert_filter == "expired":
        items_qs = items_qs.filter(
            item_type=CatalogItem.ItemType.PRODUCT,
            expiration_date__isnull=False,
            expiration_date__lt=today,
        )
    elif alert_filter == "expiring":
        items_qs = items_qs.filter(
            item_type=CatalogItem.ItemType.PRODUCT,
            expiration_date__gte=today,
            expiration_date__lte=today + timedelta(days=60),
        )

    paginator = Paginator(items_qs.order_by("name"), 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "page_obj": page_obj,
        "categories": Category.objects.filter(is_active=True),
        "query": query,
        "item_type": item_type,
        "category_id": category_id,
        "alert_filter": alert_filter,
        "show_inactive": show_inactive,
    }
    if request.headers.get("HX-Request") == "true":
        return render(request, "inventory/partials/catalog_table.html", context)
    return render(request, "inventory/catalog_list.html", context)


@role_required(User.Role.ADMIN)
def item_create_view(request):
    if request.method == "POST":
        form = CatalogItemForm(request.POST, is_edit=False)
        if form.is_valid():
            initial_stock = form.cleaned_data.get("stock_quantity") or Decimal("0.000")
            item = form.save(commit=False)
            item.stock_quantity = Decimal("0.000")
            item.save()

            if item.is_product and initial_stock > Decimal("0"):
                try:
                    adjust_stock(
                        item_id=item.pk,
                        quantity_delta=initial_stock,
                        movement_type=StockMovement.MovementType.PURCHASE_IN,
                        user=request.user,
                        reason="Stock inicial de creación",
                        reference="ALTA-ITEM",
                        unit_cost=item.cost_price,
                        batch_number=item.batch_number,
                        expiration_date=item.expiration_date,
                        request=request,
                    )
                except StockError as exc:
                    messages.warning(request, f"Ítem creado sin stock inicial: {exc}")

            log_audit(
                request,
                action="CREATE_CATALOG_ITEM",
                model_name="CatalogItem",
                object_id=item.pk,
                detail=f"Creado ítem '{item.name}' ({item.get_item_type_display()}) - Precio {item.sale_price}",
            )
            messages.success(request, f"'{item.name}' agregado al catálogo.")
            return redirect("inventory:item_detail", pk=item.pk)
    else:
        form = CatalogItemForm(is_edit=False)

    return render(
        request,
        "inventory/item_form.html",
        {"form": form, "is_edit": False, "item": None},
    )


@login_required
def item_detail_view(request, pk: int):
    item = get_object_or_404(CatalogItem.objects.select_related("category"), pk=pk)
    movements = item.movements.select_related("created_by")[:30] if item.is_product else []
    return render(
        request,
        "inventory/item_detail.html",
        {"item": item, "movements": movements},
    )


@role_required(User.Role.ADMIN)
def item_update_view(request, pk: int):
    item = get_object_or_404(CatalogItem, pk=pk)
    if request.method == "POST":
        form = CatalogItemForm(request.POST, instance=item, is_edit=True)
        if form.is_valid():
            updated = form.save()
            log_audit(
                request,
                action="UPDATE_CATALOG_ITEM",
                model_name="CatalogItem",
                object_id=updated.pk,
                detail=f"Actualizado ítem '{updated.name}' - Precio venta {updated.sale_price}",
            )
            messages.success(request, f"'{updated.name}' actualizado correctamente.")
            return redirect("inventory:item_detail", pk=updated.pk)
    else:
        form = CatalogItemForm(instance=item, is_edit=True)

    return render(
        request,
        "inventory/item_form.html",
        {"form": form, "is_edit": True, "item": item},
    )


@role_required(User.Role.ADMIN)
@require_POST
def item_toggle_active_view(request, pk: int):
    item = get_object_or_404(CatalogItem, pk=pk)
    item.is_active = not item.is_active
    item.save(update_fields=["is_active", "updated_at"])
    state_label = "activado" if item.is_active else "desactivado"
    log_audit(
        request,
        action="TOGGLE_CATALOG_ITEM",
        model_name="CatalogItem",
        object_id=item.pk,
        detail=f"Ítem '{item.name}' {state_label}.",
    )
    messages.success(request, f"'{item.name}' {state_label}.")
    return redirect("inventory:item_detail", pk=item.pk)


@role_required(User.Role.ADMIN)
def stock_movement_create_view(request, pk: int):
    item = get_object_or_404(CatalogItem, pk=pk)
    if not item.is_product:
        messages.warning(request, "Los servicios no manejan inventario físico.")
        return redirect("inventory:item_detail", pk=item.pk)

    if request.method == "POST":
        form = ManualStockMovementForm(request.POST)
        if form.is_valid():
            m_type = form.cleaned_data["movement_type"]
            qty = form.cleaned_data["quantity"]
            if m_type in {
                StockMovement.MovementType.ADJUSTMENT_OUT,
                StockMovement.MovementType.EXPIRED_LOSS,
            }:
                qty = -qty

            try:
                adjust_stock(
                    item_id=item.pk,
                    quantity_delta=qty,
                    movement_type=m_type,
                    user=request.user,
                    reason=form.cleaned_data.get("reason", ""),
                    reference=form.cleaned_data.get("reference", ""),
                    unit_cost=form.cleaned_data.get("unit_cost"),
                    batch_number=form.cleaned_data.get("batch_number", ""),
                    expiration_date=form.cleaned_data.get("expiration_date"),
                    request=request,
                )
                messages.success(request, f"Movimiento registrado en Kardex para '{item.name}'.")
                return redirect("inventory:item_detail", pk=item.pk)
            except StockError as exc:
                form.add_error(None, str(exc))
    else:
        form = ManualStockMovementForm(initial={"unit_cost": item.cost_price})

    return render(
        request,
        "inventory/movement_form.html",
        {"form": form, "item": item},
    )


@role_required(User.Role.ADMIN)
def kardex_list_view(request):
    query = request.GET.get("q", "").strip()
    movement_type = request.GET.get("movement_type", "").strip()

    movements_qs = StockMovement.objects.select_related("item", "created_by")
    if query:
        movements_qs = movements_qs.filter(
            Q(item__name__icontains=query)
            | Q(item__sku_barcode__icontains=query)
            | Q(reference__icontains=query)
            | Q(reason__icontains=query)
        )
    if movement_type:
        movements_qs = movements_qs.filter(movement_type=movement_type)

    paginator = Paginator(movements_qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "inventory/kardex_list.html",
        {
            "page_obj": page_obj,
            "query": query,
            "movement_type": movement_type,
            "movement_choices": StockMovement.MovementType.choices,
        },
    )


@login_required
def inventory_alerts_view(request):
    alerts_data = get_inventory_alerts()
    return render(request, "inventory/alerts.html", alerts_data)


@role_required(User.Role.ADMIN)
def catalog_import_view(request):
    result = None
    if request.method == "POST":
        form = CatalogImportForm(request.POST, request.FILES)
        if form.is_valid():
            result = import_catalog_from_excel(
                form.cleaned_data["excel_file"],
                user=request.user,
                request=request,
            )
            if not result["errors"]:
                messages.success(
                    request,
                    f"Importación completada: {result['created']} creados, {result['updated']} actualizados.",
                )
            else:
                messages.warning(
                    request,
                    f"Importación parcial: {result['created']} creados, {result['updated']} actualizados, {len(result['errors'])} filas con error.",
                )
    else:
        form = CatalogImportForm()

    return render(request, "inventory/import_form.html", {"form": form, "result": result})


@role_required(User.Role.ADMIN)
def catalog_import_template_view(request):
    content = generate_excel_template_bytes()
    response = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="plantilla_catalogo_alfavet.xlsx"'
    return response


import json
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AuditLog, ClinicConfig, User
from apps.appointments.models import Appointment
from apps.clients.models import Owner, Pet, Species
from apps.clinical.models import ChargeOrder, Consultation
from apps.clinical.services import save_consultation_charge_order
from apps.inventory.models import CatalogItem, Category, StockMovement

from .models import CashRegisterSession, Sale, SalePayment
from .services import (
    POSError,
    calculate_el_salvador_totals,
    close_cash_session,
    complete_sale,
    open_cash_session,
    register_cash_movement,
    void_sale,
)


class PosStageFiveTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(
            username="admin_pos",
            password="Password123!",
            role=User.Role.ADMIN,
        )
        self.vet_user = User.objects.create_user(
            username="vet_pos",
            password="Password123!",
            role=User.Role.VET,
        )
        self.cashier_user = User.objects.create_user(
            username="cajero_pos",
            password="Password123!",
            role=User.Role.CASHIER,
        )

        self.species = Species.objects.create(name="Perro")
        self.owner = Owner.objects.create(full_name="María José Valle", phone_whatsapp="7555-8888")
        self.pet = Pet.objects.create(owner=self.owner, name="Coco", species=self.species)

        self.cat_food = Category.objects.create(name="Alimentos", is_service_category=False)
        self.cat_srv = Category.objects.create(name="Consultas", is_service_category=True)

        self.prod_bulk = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            sku_barcode="77001122",
            name="Croquetas Premium",
            category=self.cat_food,
            unit_label="kg",
            allow_fractional=True,
            cost_price=Decimal("2.00"),
            sale_price=Decimal("4.00"),
            stock_quantity=Decimal("10.000"),
        )
        self.prod_collar = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            sku_barcode="77009999",
            name="Collar Antipulgas",
            category=self.cat_food,
            unit_label="Unidad",
            allow_fractional=False,
            cost_price=Decimal("5.00"),
            sale_price=Decimal("11.30"),
            stock_quantity=Decimal("2.000"),
        )
        self.prod_exempt = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            name="Medicamento Exento",
            category=self.cat_food,
            is_tax_exempt=True,
            sale_price=Decimal("10.00"),
            stock_quantity=Decimal("5.000"),
        )
        self.srv_consult = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.SERVICE,
            name="Consulta General",
            category=self.cat_srv,
            sale_price=Decimal("15.00"),
        )

    def test_el_salvador_iva_13_included_and_excluded_totals(self):
        lines = [
            {"line_total": Decimal("11.30"), "discount": Decimal("0.00"), "is_tax_exempt": False},
            {"line_total": Decimal("10.00"), "discount": Decimal("0.00"), "is_tax_exempt": True},
        ]
        inc = calculate_el_salvador_totals(lines, Decimal("13.00"), ClinicConfig.TaxMode.INCLUDED)
        self.assertEqual(inc["taxable_subtotal"], Decimal("10.00"))
        self.assertEqual(inc["tax_total"], Decimal("1.30"))
        self.assertEqual(inc["exempt_subtotal"], Decimal("10.00"))
        self.assertEqual(inc["subtotal"], Decimal("20.00"))
        self.assertEqual(inc["total"], Decimal("21.30"))

        exc = calculate_el_salvador_totals(
            [{"line_total": Decimal("10.00"), "discount": Decimal("0.00"), "is_tax_exempt": False}],
            Decimal("13.00"),
            ClinicConfig.TaxMode.EXCLUDED,
        )
        self.assertEqual(exc["taxable_subtotal"], Decimal("10.00"))
        self.assertEqual(exc["tax_total"], Decimal("1.30"))
        self.assertEqual(exc["total"], Decimal("11.30"))

    def test_atomic_sale_requires_open_cash_and_rolls_back_on_insufficient_stock(self):
        # Sin caja abierta falla
        with self.assertRaises(POSError):
            complete_sale(
                self.cashier_user,
                items_data=[{"catalog_item_id": self.prod_collar.pk, "quantity": "1"}],
                payments_data=[{"method": SalePayment.Method.CASH, "amount": "11.30"}],
            )

        open_cash_session(self.cashier_user, Decimal("25.00"))

        # Si el segundo ítem falla por stock insuficiente, el primer ítem NO debe descontar
        with self.assertRaises(POSError):
            complete_sale(
                self.cashier_user,
                items_data=[
                    {"catalog_item_id": self.prod_bulk.pk, "quantity": "1.250"},
                    {"catalog_item_id": self.prod_collar.pk, "quantity": "5"},
                ],
                payments_data=[{"method": SalePayment.Method.CASH, "amount": "100.00"}],
            )
        self.prod_bulk.refresh_from_db()
        self.assertEqual(self.prod_bulk.stock_quantity, Decimal("10.000"))
        self.assertEqual(Sale.objects.count(), 0)

    def test_clinical_order_checkout_mixed_payment_kardex_and_cash_close(self):
        session = open_cash_session(self.cashier_user, Decimal("50.00"))
        now = timezone.now()
        appt = Appointment.objects.create(
            pet=self.pet,
            appointment_type=Appointment.AppointmentType.CONSULTATION,
            start_datetime=now,
            end_datetime=now + timedelta(minutes=30),
            status=Appointment.Status.IN_PROGRESS,
            reason="Chequeo",
        )
        cons = Consultation.objects.create(pet=self.pet, appointment=appt, vet=self.vet_user, subjective="Chequeo")
        order = save_consultation_charge_order(
            cons,
            items_data=[
                {"catalog_item_id": self.srv_consult.pk, "quantity": "1", "unit_price": "15.00"},
            ],
            user=self.vet_user,
        )

        # Cajero cobra orden ($15) + 1.250 kg croquetas ($5.00) = $20.00 con pago mixto ($12 tarjeta + $10 efectivo => vuelto $2.00)
        self.client.force_login(self.cashier_user)
        resp = self.client.post(
            reverse("pos:checkout"),
            data=json.dumps(
                {
                    "charge_order_id": order.pk,
                    "owner_id": self.owner.pk,
                    "items": [
                        {"catalog_item_id": self.srv_consult.pk, "quantity": "1", "unit_price": "15.00"},
                        {"catalog_item_id": self.prod_bulk.pk, "quantity": "1.250", "unit_price": "4.00"},
                    ],
                    "payments": [
                        {"method": SalePayment.Method.CARD, "amount": "12.00", "reference": "POS-991"},
                        {"method": SalePayment.Method.CASH, "amount": "10.00"},
                    ],
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["total"], "20.00")
        self.assertEqual(data["change_due"], "2.00")

        order.refresh_from_db()
        appt.refresh_from_db()
        self.prod_bulk.refresh_from_db()
        self.assertEqual(order.status, ChargeOrder.Status.PAID)
        self.assertEqual(appt.status, Appointment.Status.COMPLETED)
        self.assertEqual(self.prod_bulk.stock_quantity, Decimal("8.750"))

        # Egreso menor de caja ($3.00) y cierre
        register_cash_movement(session, "CASH_OUT", Decimal("3.00"), "Agua garrafón", self.cashier_user)
        closed = close_cash_session(session, self.cashier_user, counted_cash=Decimal("55.00"))
        # Esperado: 50.00 apertura + 8.00 efectivo aplicado - 3.00 egreso = 55.00
        self.assertEqual(closed.expected_cash, Decimal("55.00"))
        self.assertEqual(closed.difference, Decimal("0.00"))

        # Ticket ajustable en 58mm, 80mm y carta
        sale = Sale.objects.get(pk=data["sale_id"])
        for fmt in ("58MM", "80MM", "LETTER"):
            resp_t = self.client.get(f"{reverse('pos:ticket_print', kwargs={'pk': sale.pk})}?format={fmt}")
            self.assertEqual(resp_t.status_code, 200)
            self.assertContains(resp_t, sale.sale_number)
            self.assertContains(resp_t, "IVA (13.00%)")

    def test_role_permissions_and_admin_void_reverses_stock_and_order(self):
        session = open_cash_session(self.cashier_user, Decimal("20.00"))
        sale = complete_sale(
            self.cashier_user,
            items_data=[{"catalog_item_id": self.prod_collar.pk, "quantity": "1"}],
            payments_data=[{"method": SalePayment.Method.CASH, "amount": "11.30"}],
            owner=self.owner,
        )
        self.prod_collar.refresh_from_db()
        self.assertEqual(self.prod_collar.stock_quantity, Decimal("1.000"))

        # Veterinario no entra al POS ni caja
        self.client.force_login(self.vet_user)
        self.assertEqual(self.client.get(reverse("pos:terminal")).status_code, 403)
        self.assertEqual(self.client.get(reverse("pos:cash_session")).status_code, 403)

        # Cajero no puede anular ventas
        self.client.force_login(self.cashier_user)
        self.assertEqual(
            self.client.post(reverse("pos:sale_void", kwargs={"pk": sale.pk}), {"void_reason": "Error"}).status_code,
            403,
        )

        # Admin anula y reversa Kardex
        self.client.force_login(self.admin_user)
        resp_void = self.client.post(
            reverse("pos:sale_void", kwargs={"pk": sale.pk}),
            {"void_reason": "Cliente desistió"},
        )
        self.assertRedirects(resp_void, reverse("pos:sale_detail", kwargs={"pk": sale.pk}))

        sale.refresh_from_db()
        self.prod_collar.refresh_from_db()
        self.assertEqual(sale.status, Sale.Status.VOIDED)
        self.assertEqual(self.prod_collar.stock_quantity, Decimal("2.000"))
        self.assertTrue(
            StockMovement.objects.filter(
                item=self.prod_collar,
                movement_type=StockMovement.MovementType.VOID_RETURN,
                quantity=Decimal("1.000"),
            ).exists()
        )
        self.assertTrue(AuditLog.objects.filter(action="VOID_SALE", object_id=str(sale.pk)).exists())

        # En resumen de caja ya no suma la venta anulada
        summary = session.calculate_summary()
        self.assertEqual(summary["sales_count"], 0)
        self.assertEqual(summary["voided_count"], 1)
        self.assertEqual(summary["expected_cash"], Decimal("20.00"))


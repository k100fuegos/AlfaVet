from datetime import timedelta
from decimal import Decimal
from io import BytesIO

import openpyxl
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AuditLog, User

from .models import CatalogItem, Category, StockMovement
from .services import EXCEL_HEADERS, StockError, adjust_stock, get_inventory_alerts, import_catalog_from_excel


class InventoryStageTwoTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(
            username="admin_inv",
            password="Password123!",
            role=User.Role.ADMIN,
        )
        self.vet_user = User.objects.create_user(
            username="vet_inv",
            password="Password123!",
            role=User.Role.VET,
        )
        self.cashier_user = User.objects.create_user(
            username="cashier_inv",
            password="Password123!",
            role=User.Role.CASHIER,
        )
        self.cat_food = Category.objects.create(name="Alimentos", is_service_category=False)
        self.cat_pharma = Category.objects.create(name="Farmacia", is_service_category=False)
        self.cat_grooming = Category.objects.create(name="Peluquería", is_service_category=True)

    def test_sku_blank_normalizes_to_none_and_bulk_decimal_validation(self):
        p1 = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            sku_barcode="",
            name="Collar Antipulgas",
            category=self.cat_pharma,
            cost_price=Decimal("4.00"),
            sale_price=Decimal("8.50"),
            allow_fractional=False,
            stock_quantity=Decimal("5.000"),
        )
        p2 = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            sku_barcode="   ",
            name="Croquetas Adulto",
            category=self.cat_food,
            unit_label="kg",
            cost_price=Decimal("2.00"),
            sale_price=Decimal("3.50"),
            allow_fractional=True,
            stock_quantity=Decimal("20.000"),
        )
        self.assertIsNone(p1.sku_barcode)
        self.assertIsNone(p2.sku_barcode)

        # Producto entero no acepta decimales
        with self.assertRaises(StockError):
            adjust_stock(p1.pk, Decimal("-0.500"), StockMovement.MovementType.SALE_OUT, user=self.admin_user)

        # Producto fraccionado sí acepta decimales exactos
        mov = adjust_stock(
            p2.pk,
            Decimal("-1.250"),
            StockMovement.MovementType.SALE_OUT,
            user=self.admin_user,
            reference="V-TEST-01",
        )
        p2.refresh_from_db()
        self.assertEqual(p2.stock_quantity, Decimal("18.750"))
        self.assertEqual(mov.previous_stock, Decimal("20.000"))
        self.assertEqual(mov.new_stock, Decimal("18.750"))

    def test_adjust_stock_insufficient_and_service_rejection_and_audit(self):
        prod = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            name="Amoxicilina 500mg",
            category=self.cat_pharma,
            cost_price=Decimal("0.30"),
            sale_price=Decimal("0.75"),
            stock_quantity=Decimal("3.000"),
        )
        srv = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.SERVICE,
            name="Baño Perro Mediano",
            category=self.cat_grooming,
            sale_price=Decimal("18.00"),
        )

        # No permite stock negativo
        with self.assertRaises(StockError):
            adjust_stock(prod.pk, Decimal("-5.000"), StockMovement.MovementType.ADJUSTMENT_OUT, user=self.admin_user, reason="Merma")
        prod.refresh_from_db()
        self.assertEqual(prod.stock_quantity, Decimal("3.000"))

        # Servicio no mueve stock
        with self.assertRaises(StockError):
            adjust_stock(srv.pk, Decimal("1"), StockMovement.MovementType.PURCHASE_IN, user=self.admin_user)

        # Compra actualiza stock, costo, lote y genera AuditLog
        exp = timezone.localdate() + timedelta(days=120)
        adjust_stock(
            prod.pk,
            Decimal("10.000"),
            StockMovement.MovementType.PURCHASE_IN,
            user=self.admin_user,
            unit_cost=Decimal("0.35"),
            batch_number="LOTE-99",
            expiration_date=exp,
            reason="Compra proveedor",
        )
        prod.refresh_from_db()
        self.assertEqual(prod.stock_quantity, Decimal("13.000"))
        self.assertEqual(prod.cost_price, Decimal("0.35"))
        self.assertEqual(prod.batch_number, "LOTE-99")
        self.assertTrue(AuditLog.objects.filter(action="STOCK_PURCHASE_IN", object_id=str(prod.pk)).exists())

    def test_expiry_traffic_light_and_low_stock_alerts(self):
        today = timezone.localdate()
        expired = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            name="Vacuna Vencida",
            category=self.cat_pharma,
            stock_quantity=Decimal("2.000"),
            expiration_date=today - timedelta(days=2),
        )
        critical = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            name="Antibiótico Crítico",
            category=self.cat_pharma,
            stock_quantity=Decimal("1.000"),
            min_stock=Decimal("3.000"),
            expiration_date=today + timedelta(days=15),
        )
        warning = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            name="Gotas Alerta",
            category=self.cat_pharma,
            stock_quantity=Decimal("10.000"),
            expiration_date=today + timedelta(days=45),
        )
        healthy = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            name="Shampoo Sano",
            category=self.cat_pharma,
            stock_quantity=Decimal("12.000"),
            min_stock=Decimal("2.000"),
            expiration_date=today + timedelta(days=180),
        )

        self.assertEqual(expired.expiry_status, "EXPIRED")
        self.assertEqual(critical.expiry_status, "CRITICAL")
        self.assertTrue(critical.is_low_stock)
        self.assertEqual(warning.expiry_status, "WARNING")
        self.assertEqual(healthy.expiry_status, "OK")
        self.assertFalse(healthy.is_low_stock)

        alerts = get_inventory_alerts()
        self.assertEqual(alerts["expired_items"], [expired])
        self.assertEqual(alerts["expiring_30_items"], [critical])
        self.assertEqual(alerts["expiring_60_items"], [warning])
        self.assertEqual(alerts["low_stock_items"], [critical])

    def test_role_security_and_cost_hiding(self):
        prod = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            name="Antiparasitario X",
            category=self.cat_pharma,
            cost_price=Decimal("7.77"),
            sale_price=Decimal("14.50"),
            stock_quantity=Decimal("8.000"),
        )

        admin_only_urls = [
            reverse("inventory:item_create"),
            reverse("inventory:item_update", kwargs={"pk": prod.pk}),
            reverse("inventory:stock_movement_create", kwargs={"pk": prod.pk}),
            reverse("inventory:kardex_list"),
            reverse("inventory:import"),
        ]

        for user in (self.cashier_user, self.vet_user):
            self.client.force_login(user)
            for url in admin_only_urls:
                self.assertEqual(self.client.get(url).status_code, 403)

            # Puede ver catálogo y detalle pero NO el precio de costo
            resp_list = self.client.get(reverse("inventory:catalog_list"))
            self.assertEqual(resp_list.status_code, 200)
            self.assertContains(resp_list, "14.50")
            self.assertNotContains(resp_list, "7.77")

            resp_det = self.client.get(reverse("inventory:item_detail", kwargs={"pk": prod.pk}))
            self.assertEqual(resp_det.status_code, 200)
            self.assertNotContains(resp_det, "7.77")

        self.client.force_login(self.admin_user)
        resp_admin_det = self.client.get(reverse("inventory:item_detail", kwargs={"pk": prod.pk}))
        self.assertEqual(resp_admin_det.status_code, 200)
        self.assertContains(resp_admin_det, "7.77")

    def test_excel_import_creates_items_and_kardex(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(EXCEL_HEADERS)
        ws.append(["PRODUCT", "BAR-001", "Alimento Gato Granel", "Alimentos", "kg", "SI", "2.40", "4.00", "NO", "15.500", "3.000", "L1", "2027-05-01"])
        ws.append(["SERVICE", "SRV-001", "Corte de Uñas", "Peluquería", "Servicio", "NO", "0.00", "6.00", "NO", "0", "0", "", ""])

        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        uploaded = SimpleUploadedFile(
            "catalogo.xlsx",
            buffer.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        result = import_catalog_from_excel(uploaded, user=self.admin_user)
        self.assertEqual(result["created"], 2)
        self.assertEqual(result["errors"], [])

        cat_food = CatalogItem.objects.get(sku_barcode="BAR-001")
        self.assertTrue(cat_food.allow_fractional)
        self.assertEqual(cat_food.stock_quantity, Decimal("15.500"))
        self.assertTrue(
            StockMovement.objects.filter(
                item=cat_food,
                movement_type=StockMovement.MovementType.PURCHASE_IN,
                quantity=Decimal("15.500"),
            ).exists()
        )


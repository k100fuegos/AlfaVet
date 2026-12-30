import tempfile
import zipfile
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import openpyxl
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AuditLog, User
from apps.appointments.models import Appointment
from apps.clients.models import Owner, Pet, Species
from apps.clinical.models import PreventiveRecord
from apps.inventory.models import CatalogItem, Category
from apps.pos.models import SalePayment
from apps.pos.services import complete_sale, open_cash_session

from .backup_service import create_local_backup, find_mariadb_dump_binary
from .services import export_sales_excel_bytes, get_pending_reminders, get_sales_report


class ReportsStageSixTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(
            username="admin_rep",
            password="Password123!",
            role=User.Role.ADMIN,
        )
        self.vet_user = User.objects.create_user(
            username="vet_rep",
            password="Password123!",
            role=User.Role.VET,
        )
        self.cashier_user = User.objects.create_user(
            username="cajero_rep",
            password="Password123!",
            role=User.Role.CASHIER,
        )

        self.species = Species.objects.create(name="Perro")
        self.owner = Owner.objects.create(full_name="Claudia Torres", phone_whatsapp="7888-9900")
        self.pet = Pet.objects.create(owner=self.owner, name="Toby", species=self.species)

        self.cat_food = Category.objects.create(name="Alimentos", is_service_category=False)
        self.product = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            name="Croquetas 1kg",
            category=self.cat_food,
            cost_price=Decimal("5.00"),
            sale_price=Decimal("11.30"),
            stock_quantity=Decimal("10.000"),
        )

    def test_whatsapp_reminders_generation_mark_sent_and_offline_print(self):
        tomorrow = timezone.now() + timedelta(days=1)
        appt = Appointment.objects.create(
            pet=self.pet,
            appointment_type=Appointment.AppointmentType.CONSULTATION,
            start_datetime=tomorrow,
            end_datetime=tomorrow + timedelta(minutes=30),
            status=Appointment.Status.SCHEDULED,
            reason="Control anual",
        )
        rec = PreventiveRecord.objects.create(
            pet=self.pet,
            record_type=PreventiveRecord.RecordType.VACCINE,
            product_name="Antirrábica",
            applied_date=timezone.localdate() - timedelta(days=360),
            next_due_date=timezone.localdate() + timedelta(days=3),
            applied_by=self.vet_user,
        )

        reminders = get_pending_reminders(days_ahead=7)
        self.assertEqual(len(reminders["appointment_reminders"]), 1)
        self.assertEqual(len(reminders["preventive_reminders"]), 1)
        self.assertEqual(reminders["pending_count"], 2)
        self.assertTrue(reminders["appointment_reminders"][0]["wa_url"].startswith("https://wa.me/50378889900?text="))
        self.assertIn("Toby", reminders["preventive_reminders"][0]["message"])

        self.client.force_login(self.cashier_user)
        resp_inbox = self.client.get(reverse("reports:reminders"))
        self.assertEqual(resp_inbox.status_code, 200)
        self.assertContains(resp_inbox, "Copiar Mensaje")

        resp_print = self.client.get(reverse("reports:reminders_print"))
        self.assertEqual(resp_print.status_code, 200)
        self.assertContains(resp_print, "7888-9900")

        resp_mark = self.client.post(
            reverse("reports:mark_reminder_sent"),
            {"kind": "preventive", "pk": rec.pk},
        )
        self.assertRedirects(resp_mark, reverse("reports:reminders"))
        rec.refresh_from_db()
        self.assertTrue(rec.reminder_sent)
        self.assertEqual(get_pending_reminders(days_ahead=7)["pending_count"], 1)
        self.assertFalse(appt.reminder_sent)

    def test_financial_report_excel_export_and_role_restrictions(self):
        open_cash_session(self.cashier_user, Decimal("10.00"))
        complete_sale(
            self.cashier_user,
            items_data=[{"catalog_item_id": self.product.pk, "quantity": "2"}],
            payments_data=[{"method": SalePayment.Method.CASH, "amount": "22.60"}],
            owner=self.owner,
        )

        today = timezone.localdate()
        rep = get_sales_report(today, today)
        self.assertEqual(rep["sales_count"], 1)
        self.assertEqual(rep["gross_total"], Decimal("22.60"))
        self.assertEqual(rep["tax_total"], Decimal("2.60"))
        self.assertEqual(rep["estimated_cost"], Decimal("10.00"))
        self.assertEqual(rep["estimated_profit"], Decimal("10.00"))

        xlsx_bytes = export_sales_excel_bytes(today, today)
        wb = openpyxl.load_workbook(BytesIO(xlsx_bytes))
        self.assertIn("Ventas", wb.sheetnames)
        self.assertIn("Resumen", wb.sheetnames)
        self.assertEqual(wb["Ventas"].max_row, 2)

        # Cajero y Vet NO acceden a finanzas ni respaldos
        for user in (self.cashier_user, self.vet_user):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("reports:financial")).status_code, 403)
            self.assertEqual(self.client.get(reverse("reports:export_sales_excel")).status_code, 403)
            self.assertEqual(self.client.get(reverse("reports:backups")).status_code, 403)

        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(reverse("reports:financial")).status_code, 200)
        self.assertEqual(self.client.get(reverse("reports:backups")).status_code, 200)

    def test_real_mariadb_local_backup_generates_valid_zip(self):
        dump_bin = find_mariadb_dump_binary()
        self.assertIsNotNone(dump_bin)

        with tempfile.TemporaryDirectory() as tmpdir:
            info = create_local_backup(target_dir=tmpdir, user=self.admin_user)
            zip_path = Path(info["path"])
            self.assertTrue(zip_path.is_file())
            self.assertGreater(info["size_bytes"], 500)

            with zipfile.ZipFile(zip_path, "r") as zf:
                names = zf.namelist()
                self.assertEqual(len(names), 1)
                self.assertTrue(names[0].endswith(".sql"))
                sql_sample = zf.read(names[0]).decode("utf-8", errors="ignore")
                self.assertIn("cuentas_configuracion_clinica", sql_sample)

            self.assertTrue(AuditLog.objects.filter(action="CREATE_DB_BACKUP", object_id=info["filename"]).exists())


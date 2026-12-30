from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import AuditLog, ClinicConfig, User


class AccountsStageZeroTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(
            username="admin_test",
            password="Password123!",
            role=User.Role.ADMIN,
        )
        self.vet_user = User.objects.create_user(
            username="vet_test",
            password="Password123!",
            role=User.Role.VET,
        )
        self.cashier_user = User.objects.create_user(
            username="cajero_test",
            password="Password123!",
            role=User.Role.CASHIER,
        )

    def test_role_properties(self):
        self.assertTrue(self.admin_user.is_admin_role)
        self.assertTrue(self.vet_user.is_vet_role)
        self.assertTrue(self.cashier_user.is_cashier_role)
        self.assertFalse(self.cashier_user.is_admin_role)

    def test_clinic_config_singleton_defaults(self):
        config = ClinicConfig.get_solo()
        self.assertEqual(config.pk, 1)
        self.assertEqual(config.currency_symbol, "$")
        self.assertEqual(config.tax_rate, Decimal("13.00"))
        self.assertEqual(config.tax_mode, ClinicConfig.TaxMode.INCLUDED)
        self.assertEqual(config.ticket_format, ClinicConfig.TicketFormat.MM80)

    def test_anonymous_redirects_to_login(self):
        response = self.client.get(reverse("accounts:dashboard"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('accounts:dashboard')}")

    def test_role_protection_on_admin_routes(self):
        protected_urls = [
            reverse("accounts:clinic_config"),
            reverse("accounts:user_list"),
            reverse("accounts:audit_list"),
        ]

        for user in (self.vet_user, self.cashier_user):
            self.client.force_login(user)
            for url in protected_urls:
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 403)

        self.client.force_login(self.admin_user)
        for url in protected_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)

    def test_update_clinic_config_persists_and_audits(self):
        self.client.force_login(self.admin_user)
        config = ClinicConfig.get_solo()
        response = self.client.post(
            reverse("accounts:clinic_config"),
            data={
                "clinic_name": "Veterinaria El Salvador",
                "legal_name": "Veterinaria SV S.A. de C.V.",
                "nit": "0614-010120-101-1",
                "nrc": "123456-7",
                "phone": "+503 2222-3333",
                "address": "San Salvador",
                "currency_symbol": "$",
                "tax_rate": "13.00",
                "tax_mode": ClinicConfig.TaxMode.EXCLUDED,
                "ticket_format": ClinicConfig.TicketFormat.MM58,
                "ticket_footer": "Gracias por su visita",
                "local_network_url": "http://127.0.0.1:8000",
                "backup_local_path": r"D:\Respaldos_AlfaVet",
                "whatsapp_appointment_template": config.whatsapp_appointment_template,
                "whatsapp_vaccine_template": config.whatsapp_vaccine_template,
            },
        )
        self.assertRedirects(response, reverse("accounts:clinic_config"))
        config.refresh_from_db()
        self.assertEqual(config.ticket_format, ClinicConfig.TicketFormat.MM58)
        self.assertEqual(config.tax_mode, ClinicConfig.TaxMode.EXCLUDED)
        self.assertEqual(config.backup_local_path, r"D:\Respaldos_AlfaVet")
        self.assertTrue(AuditLog.objects.filter(action="UPDATE_CONFIG", user=self.admin_user).exists())

    def test_create_staff_user_and_audit(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(
            reverse("accounts:user_create"),
            data={
                "username": "dra_garcia",
                "first_name": "Ana",
                "last_name": "García",
                "email": "ana@alfavet.local",
                "phone": "7000-1122",
                "role": User.Role.VET,
                "is_active": "on",
                "password1": "VetSecure2026!",
                "password2": "VetSecure2026!",
            },
        )
        self.assertRedirects(response, reverse("accounts:user_list"))
        created = User.objects.get(username="dra_garcia")
        self.assertEqual(created.role, User.Role.VET)
        self.assertTrue(AuditLog.objects.filter(action="CREATE_USER", object_id=str(created.pk)).exists())


from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AuditLog, User
from apps.appointments.models import Appointment
from apps.clients.models import Owner, Pet, Species
from apps.inventory.models import CatalogItem, Category

from .models import ChargeOrder, Consultation, PreventiveRecord
from .services import create_appointment_charge_order, get_pet_weight_series, save_consultation_charge_order


class ClinicalStageFourTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(
            username="admin_clin",
            password="Password123!",
            role=User.Role.ADMIN,
        )
        self.vet_user = User.objects.create_user(
            username="vet_clin",
            first_name="Dr. Mateo",
            password="Password123!",
            role=User.Role.VET,
        )
        self.cashier_user = User.objects.create_user(
            username="cashier_clin",
            password="Password123!",
            role=User.Role.CASHIER,
        )

        self.species = Species.objects.create(name="Perro")
        self.owner = Owner.objects.create(full_name="Karla Méndez", phone_whatsapp="7333-4444")
        self.pet = Pet.objects.create(
            owner=self.owner,
            name="Boby",
            species=self.species,
            current_weight_kg=Decimal("10.00"),
        )

        self.cat_srv = Category.objects.create(name="Consultas", is_service_category=True)
        self.cat_pharma = Category.objects.create(name="Farmacia", is_service_category=False)

        self.srv_consult = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.SERVICE,
            name="Consulta General",
            category=self.cat_srv,
            sale_price=Decimal("15.00"),
        )
        self.srv_groom = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.SERVICE,
            name="Baño Medicado",
            category=self.cat_srv,
            sale_price=Decimal("20.00"),
        )
        self.prod_bulk = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            name="Alimento Medicado",
            category=self.cat_pharma,
            unit_label="kg",
            allow_fractional=True,
            sale_price=Decimal("4.00"),
            stock_quantity=Decimal("10.000"),
            batch_number="L-55",
        )
        self.prod_vaccine = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.PRODUCT,
            name="Vacuna Séxtuple",
            category=self.cat_pharma,
            unit_label="Dosis",
            sale_price=Decimal("18.00"),
            stock_quantity=Decimal("5.000"),
            batch_number="VAC-2026",
        )

    def test_consultation_updates_pet_weight_links_appointment_and_weight_series(self):
        now = timezone.now()
        appt = Appointment.objects.create(
            pet=self.pet,
            assigned_to=self.vet_user,
            appointment_type=Appointment.AppointmentType.CONSULTATION,
            start_datetime=now,
            end_datetime=now + timedelta(minutes=30),
            status=Appointment.Status.WAITING,
            reason="Decaimiento",
        )

        self.client.force_login(self.vet_user)
        resp = self.client.post(
            f"{reverse('clinical:consultation_create')}?appointment={appt.pk}",
            data={
                "appointment_id": appt.pk,
                "pet_id": self.pet.pk,
                "weight_kg": "11.40",
                "temperature_c": "38.7",
                "heart_rate": "95",
                "respiratory_rate": "22",
                "body_condition": "3/5",
                "subjective": "Decaimiento desde ayer",
                "objective": "Mucosas rosadas",
                "assessment": "Gastritis leve",
                "plan_internal": "Aplicar antiemético inyectable interno",
                "prescription_text": "Dieta blanda 3 días y protector gástrico.",
                "action": "save",
            },
        )
        cons = Consultation.objects.get(pet=self.pet)
        self.assertRedirects(resp, reverse("clinical:consultation_detail", kwargs={"pk": cons.pk}))

        self.pet.refresh_from_db()
        appt.refresh_from_db()
        self.assertEqual(self.pet.current_weight_kg, Decimal("11.40"))
        self.assertEqual(appt.status, Appointment.Status.IN_PROGRESS)
        self.assertEqual(cons.appointment, appt)

        series = get_pet_weight_series(self.pet)
        self.assertEqual(series["weights"], [11.4])

    def test_preventive_record_autocomplete_and_due_status(self):
        today = timezone.localdate()
        rec_overdue = PreventiveRecord.objects.create(
            pet=self.pet,
            record_type=PreventiveRecord.RecordType.VACCINE,
            catalog_item=self.prod_vaccine,
            applied_date=today - timedelta(days=365),
            next_due_date=today - timedelta(days=2),
            applied_by=self.vet_user,
        )
        rec_soon = PreventiveRecord.objects.create(
            pet=self.pet,
            record_type=PreventiveRecord.RecordType.DEWORMING,
            product_name="Desparasitante Oral",
            applied_date=today,
            next_due_date=today + timedelta(days=5),
            applied_by=self.vet_user,
        )
        self.assertEqual(rec_overdue.product_name, "Vacuna Séxtuple")
        self.assertEqual(rec_overdue.batch_number, "VAC-2026")
        self.assertEqual(rec_overdue.due_status, "OVERDUE")
        self.assertEqual(rec_soon.due_status, "DUE_SOON")

    def test_role_permissions_and_prescription_privacy(self):
        cons = Consultation.objects.create(
            pet=self.pet,
            vet=self.vet_user,
            weight_kg=Decimal("10.50"),
            subjective="Revisión anual",
            assessment="Sano",
            plan_internal="SECRETO_INTERNO_CLINICA",
            prescription_text="Vitamina diaria por 15 días.",
        )

        # Cajero no puede crear ni editar consultas ni registrar vacunas
        self.client.force_login(self.cashier_user)
        self.assertEqual(self.client.get(f"{reverse('clinical:consultation_create')}?pet={self.pet.pk}").status_code, 403)
        self.assertEqual(self.client.get(reverse("clinical:consultation_update", kwargs={"pk": cons.pk})).status_code, 403)
        self.assertEqual(self.client.get(reverse("clinical:preventive_create", kwargs={"pet_pk": self.pet.pk})).status_code, 403)

        # Pero sí puede imprimir receta y ver órdenes pendientes
        resp_rx = self.client.get(reverse("clinical:prescription_print", kwargs={"pk": cons.pk}))
        self.assertEqual(resp_rx.status_code, 200)
        self.assertContains(resp_rx, "Vitamina diaria por 15 días.")
        self.assertNotContains(resp_rx, "SECRETO_INTERNO_CLINICA")

        resp_card = self.client.get(reverse("clinical:preventive_card_print", kwargs={"pet_pk": self.pet.pk}))
        self.assertEqual(resp_card.status_code, 200)

    def test_charge_order_bridge_from_consultation_and_grooming(self):
        now = timezone.now()
        appt_med = Appointment.objects.create(
            pet=self.pet,
            appointment_type=Appointment.AppointmentType.CONSULTATION,
            start_datetime=now,
            end_datetime=now + timedelta(minutes=30),
            status=Appointment.Status.IN_PROGRESS,
            reason="Consulta",
        )
        cons = Consultation.objects.create(
            pet=self.pet,
            appointment=appt_med,
            vet=self.vet_user,
            weight_kg=Decimal("10.20"),
            subjective="Control",
        )

        order = save_consultation_charge_order(
            cons,
            items_data=[
                {"catalog_item_id": self.srv_consult.pk, "quantity": "1", "unit_price": "15.00"},
                {"catalog_item_id": self.prod_bulk.pk, "quantity": "1.500", "unit_price": "4.00", "is_already_dispensed": True},
            ],
            user=self.vet_user,
            notes="Cobrar consulta y alimento",
        )
        appt_med.refresh_from_db()
        self.assertEqual(order.status, ChargeOrder.Status.PENDING)
        self.assertEqual(order.estimated_total, Decimal("21.00"))
        self.assertEqual(appt_med.status, Appointment.Status.TO_BILL)
        self.assertTrue(AuditLog.objects.filter(action="SEND_CHARGE_ORDER_TO_POS", object_id=str(order.pk)).exists())

        # Peluquería directa a POS sin consulta médica
        appt_groom = Appointment.objects.create(
            pet=self.pet,
            appointment_type=Appointment.AppointmentType.GROOMING,
            start_datetime=now + timedelta(hours=1),
            end_datetime=now + timedelta(hours=2),
            status=Appointment.Status.IN_PROGRESS,
            reason="Baño medicado",
        )
        groom_order = create_appointment_charge_order(
            appt_groom,
            items_data=[{"catalog_item_id": self.srv_groom.pk, "quantity": "1"}],
            user=self.cashier_user,
        )
        appt_groom.refresh_from_db()
        self.assertEqual(groom_order.estimated_total, Decimal("20.00"))
        self.assertEqual(appt_groom.status, Appointment.Status.TO_BILL)

        # Verificar integración en ficha de mascota
        self.client.force_login(self.vet_user)
        resp_pet = self.client.get(reverse("clients:pet_detail", kwargs={"pk": self.pet.pk}))
        self.assertEqual(resp_pet.status_code, 200)
        self.assertContains(resp_pet, "Historial Médico (1)")
        self.assertContains(resp_pet, "petWeightChart")


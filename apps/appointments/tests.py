from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AuditLog, User
from apps.clients.models import Owner, Pet, Species

from .models import Appointment


class AppointmentsStageThreeTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(
            username="admin_app",
            password="Password123!",
            role=User.Role.ADMIN,
        )
        self.vet1 = User.objects.create_user(
            username="vet_uno",
            first_name="Dr. Carlos",
            password="Password123!",
            role=User.Role.VET,
        )
        self.vet2 = User.objects.create_user(
            username="vet_dos",
            first_name="Dra. Elena",
            password="Password123!",
            role=User.Role.VET,
        )
        self.cashier_user = User.objects.create_user(
            username="cajero_app",
            password="Password123!",
            role=User.Role.CASHIER,
        )

        self.species_dog = Species.objects.create(name="Perro")
        self.owner = Owner.objects.create(full_name="Andrea Rivas", phone_whatsapp="7010-2020")
        self.pet1 = Pet.objects.create(owner=self.owner, name="Rex", species=self.species_dog)
        self.pet2 = Pet.objects.create(owner=self.owner, name="Nala", species=self.species_dog)

    def test_schedule_conflict_detection_and_overlap_override(self):
        self.client.force_login(self.cashier_user)
        base_start = timezone.localtime(timezone.now()).replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=1)
        base_end = base_start + timedelta(minutes=30)

        resp1 = self.client.post(
            reverse("appointments:create"),
            data={
                "pet": self.pet1.pk,
                "appointment_type": Appointment.AppointmentType.CONSULTATION,
                "assigned_to": self.vet1.pk,
                "start_datetime": base_start.strftime("%Y-%m-%dT%H:%M"),
                "end_datetime": base_end.strftime("%Y-%m-%dT%H:%M"),
                "reason": "Revisión general",
                "notes": "",
            },
        )
        self.assertRedirects(resp1, reverse("appointments:waiting_room"))
        self.assertEqual(Appointment.objects.count(), 1)

        # Misma hora y mismo veterinario sin sobrecupo -> rechazado
        resp_conflict = self.client.post(
            reverse("appointments:create"),
            data={
                "pet": self.pet2.pk,
                "appointment_type": Appointment.AppointmentType.VACCINATION,
                "assigned_to": self.vet1.pk,
                "start_datetime": (base_start + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M"),
                "end_datetime": (base_end + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M"),
                "reason": "Vacuna",
                "notes": "",
            },
        )
        self.assertEqual(resp_conflict.status_code, 200)
        self.assertEqual(Appointment.objects.count(), 1)

        # Con allow_overlap=on -> permitido
        resp_override = self.client.post(
            reverse("appointments:create"),
            data={
                "pet": self.pet2.pk,
                "appointment_type": Appointment.AppointmentType.VACCINATION,
                "assigned_to": self.vet1.pk,
                "start_datetime": (base_start + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M"),
                "end_datetime": (base_end + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M"),
                "reason": "Vacuna",
                "notes": "",
                "allow_overlap": "on",
            },
        )
        self.assertRedirects(resp_override, reverse("appointments:waiting_room"))
        self.assertEqual(Appointment.objects.count(), 2)

    def test_walk_in_creates_waiting_appointment_immediately(self):
        self.client.force_login(self.cashier_user)
        resp = self.client.post(
            reverse("appointments:walk_in"),
            data={
                "pet": self.pet1.pk,
                "appointment_type": Appointment.AppointmentType.GROOMING,
                "assigned_to": self.vet2.pk,
                "reason": "Baño medicado",
                "notes": "Sin cita",
            },
        )
        self.assertRedirects(resp, reverse("appointments:waiting_room"))
        appt = Appointment.objects.get(pet=self.pet1)
        self.assertTrue(appt.is_walk_in)
        self.assertTrue(appt.is_grooming)
        self.assertEqual(appt.status, Appointment.Status.WAITING)
        self.assertIsNotNone(appt.checked_in_at)
        self.assertTrue(AuditLog.objects.filter(action="CREATE_WALKIN_APPOINTMENT", object_id=str(appt.pk)).exists())

    def test_status_transitions_and_htmx_board(self):
        now = timezone.now()
        appt = Appointment.objects.create(
            pet=self.pet1,
            assigned_to=self.vet1,
            appointment_type=Appointment.AppointmentType.CONSULTATION,
            start_datetime=now,
            end_datetime=now + timedelta(minutes=30),
            reason="Control post operatorio",
        )

        self.client.force_login(self.vet1)
        today_str = timezone.localdate().strftime("%Y-%m-%d")

        for target_status in (
            Appointment.Status.WAITING,
            Appointment.Status.IN_PROGRESS,
            Appointment.Status.TO_BILL,
            Appointment.Status.COMPLETED,
        ):
            resp = self.client.post(
                reverse("appointments:change_status", kwargs={"pk": appt.pk}),
                data={
                    "status": target_status,
                    "source": "board",
                    "date": today_str,
                    "area": "all",
                },
                HTTP_HX_REQUEST="true",
            )
            self.assertEqual(resp.status_code, 200)
            self.assertNotIn("alfavetSidebar", resp.content.decode())

        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.COMPLETED)
        self.assertIsNotNone(appt.checked_in_at)
        self.assertIsNotNone(appt.started_at)
        self.assertIsNotNone(appt.completed_at)
        self.assertEqual(
            AuditLog.objects.filter(action="APPOINTMENT_STATUS", object_id=str(appt.pk)).count(),
            4,
        )

    def test_calendar_json_events_and_pet_detail_integration(self):
        now = timezone.now()
        groom_appt = Appointment.objects.create(
            pet=self.pet1,
            appointment_type=Appointment.AppointmentType.GROOMING,
            start_datetime=now,
            end_datetime=now + timedelta(minutes=45),
            reason="Corte y baño",
        )
        Appointment.objects.create(
            pet=self.pet2,
            appointment_type=Appointment.AppointmentType.CONSULTATION,
            start_datetime=now + timedelta(hours=1),
            end_datetime=now + timedelta(hours=1, minutes=30),
            reason="Tos",
        )

        self.client.force_login(self.cashier_user)
        resp_json = self.client.get(
            reverse("appointments:calendar_events"),
            {
                "start": (now - timedelta(days=1)).isoformat(),
                "end": (now + timedelta(days=1)).isoformat(),
                "appointment_type": Appointment.AppointmentType.GROOMING,
            },
        )
        self.assertEqual(resp_json.status_code, 200)
        payload = resp_json.json()
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["id"], groom_appt.pk)
        self.assertEqual(payload[0]["backgroundColor"], "#db2777")

        resp_pet = self.client.get(reverse("clients:pet_detail", kwargs={"pk": self.pet1.pk}))
        self.assertEqual(resp_pet.status_code, 200)
        self.assertContains(resp_pet, "Corte y baño")
        self.assertContains(resp_pet, "Citas (1)")

    def test_all_roles_access_and_anonymous_redirect(self):
        resp_anon = self.client.get(reverse("appointments:waiting_room"))
        self.assertEqual(resp_anon.status_code, 302)

        for user in (self.admin_user, self.vet1, self.cashier_user):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("appointments:waiting_room")).status_code, 200)
            self.assertEqual(self.client.get(reverse("appointments:calendar")).status_code, 200)


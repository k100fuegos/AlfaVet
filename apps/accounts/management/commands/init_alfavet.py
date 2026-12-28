from django.core.management.base import BaseCommand

from apps.accounts.models import ClinicConfig, User
from apps.clients.models import Species
from apps.inventory.models import Category


DEFAULT_SPECIES = [
    ("Perro", "bi-heart-pulse"),
    ("Gato", "bi-heart-fill"),
    ("Ave", "bi-feather"),
    ("Roedor / Conejo", "bi-stars"),
    ("Reptil / Exótico", "bi-shield-plus"),
]

DEFAULT_CATEGORIES = [
    ("Farmacia / Medicamentos", "Fármacos, antibióticos, analgésicos y tratamientos", False),
    ("Vacunas y Biológicos", "Dosis de vacunación y desparasitación", False),
    ("Alimentos y Snacks", "Concentrados, dietas clínicas y premios (incluye granel)", False),
    ("Accesorios e Higiene", "Collares, correas, juguetes, shampoo y camas", False),
    ("Consultas Médicas", "Consultas generales, controles y emergencias", True),
    ("Cirugía y Procedimientos", "Cirugías, suturas, hospitalización y exámenes", True),
    ("Peluquería y Estética", "Baños, cortes de pelo, limpieza de oídos y uñas", True),
]


class Command(BaseCommand):
    help = "Inicializa configuración base de AlfaVet, especies, categorías y superusuario de desarrollo."

    def handle(self, *args, **options):
        config = ClinicConfig.get_solo()
        self.stdout.write(
            self.style.SUCCESS(
                f"Configuración de clínica lista: {config.clinic_name} ({config.currency_symbol} | IVA {config.tax_rate}% | Ticket {config.ticket_format})"
            )
        )

        created_species = 0
        for name, icon_class in DEFAULT_SPECIES:
            _, created = Species.objects.get_or_create(
                name=name,
                defaults={"icon_class": icon_class, "is_active": True},
            )
            if created:
                created_species += 1
        self.stdout.write(
            self.style.SUCCESS(
                f"Especies verificadas: {Species.objects.count()} totales ({created_species} nuevas)."
            )
        )

        created_cats = 0
        for name, desc, is_srv in DEFAULT_CATEGORIES:
            _, created = Category.objects.get_or_create(
                name=name,
                defaults={"description": desc, "is_service_category": is_srv, "is_active": True},
            )
            if created:
                created_cats += 1
        self.stdout.write(
            self.style.SUCCESS(
                f"Categorías verificadas: {Category.objects.count()} totales ({created_cats} nuevas)."
            )
        )

        if not User.objects.filter(is_superuser=True).exists():
            admin_user = User.objects.create_superuser(
                username="admin",
                email="admin@alfavet.local",
                password="alfavet2026",
                first_name="Administrador",
                last_name="AlfaVet",
                role=User.Role.ADMIN,
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Usuario administrador inicial creado -> usuario: '{admin_user.username}' | contraseña: 'alfavet2026' (cámbiala en producción)."
                )
            )
        else:
            self.stdout.write("Ya existe al menos un superusuario registrado; no se creó uno nuevo.")

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import ClinicConfig, User
from apps.appointments.models import Appointment
from apps.clients.models import Owner, Pet, PetAlert, Species
from apps.clinical.models import ChargeOrder, Consultation, PreventiveRecord
from apps.clinical.services import create_appointment_charge_order, save_consultation_charge_order
from apps.inventory.models import CatalogItem, Category, StockMovement
from apps.inventory.services import adjust_stock
from apps.pos.models import CashMovement, CashRegisterSession, Sale, SalePayment
from apps.pos.services import (
    close_cash_session,
    complete_sale,
    get_open_cash_session,
    open_cash_session,
    register_cash_movement,
    void_sale,
)


class Command(BaseCommand):
    help = "Puebla MariaDB con datos realistas de prueba cubriendo todos los módulos y casos de uso de AlfaVet."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Ejecuta el sembrado aunque ya existan tutores o catálogo registrados.",
        )

    def handle(self, *args, **options):
        call_command("init_alfavet")

        if not options["force"] and (Owner.objects.exists() or CatalogItem.objects.exists()):
            self.stdout.write(
                self.style.WARNING(
                    "Ya existen registros en tutores o catálogo. Usa --force si deseas agregar datos demo adicionales."
                )
            )
            return

        with transaction.atomic():
            self._seed_all()

        self.stdout.write(self.style.SUCCESS("Poblado completo de demostración finalizado correctamente."))

    def _seed_all(self):
        today = timezone.localdate()
        tz = timezone.get_current_timezone()

        # 1. Configuración Clínica El Salvador + Personal
        config = ClinicConfig.get_solo()
        config.clinic_name = "AlfaVet Veterinaria & Pet Shop"
        config.legal_name = "Servicios Veterinarios AlfaVet S.A. de C.V."
        config.nit = "0614-150321-102-4"
        config.nrc = "298451-3"
        config.phone = "+503 2245-8900"
        config.address = "Paseo Gral. Escalón #412, San Salvador"
        config.currency_symbol = "$"
        config.tax_rate = Decimal("13.00")
        config.tax_mode = ClinicConfig.TaxMode.INCLUDED
        config.ticket_format = ClinicConfig.TicketFormat.MM80
        config.save()

        admin_user = User.objects.filter(is_superuser=True).first()
        dr_carlos, _ = User.objects.get_or_create(
            username="dr_carlos",
            defaults={
                "first_name": "Carlos",
                "last_name": "Mendoza",
                "email": "carlos@alfavet.local",
                "phone": "7100-2211",
                "role": User.Role.VET,
            },
        )
        dr_carlos.set_password("vet2026")
        dr_carlos.save()

        dra_sofia, _ = User.objects.get_or_create(
            username="dra_sofia",
            defaults={
                "first_name": "Sofía",
                "last_name": "Ramírez",
                "email": "sofia@alfavet.local",
                "phone": "7200-3344",
                "role": User.Role.VET,
            },
        )
        dra_sofia.set_password("vet2026")
        dra_sofia.save()

        cajero_ana, _ = User.objects.get_or_create(
            username="cajero_ana",
            defaults={
                "first_name": "Ana",
                "last_name": "Martínez",
                "email": "ana@alfavet.local",
                "phone": "7300-5566",
                "role": User.Role.CASHIER,
            },
        )
        cajero_ana.set_password("caja2026")
        cajero_ana.save()

        # 2. Tutores (18) y Mascotas (28)
        species_map = {s.name: s for s in Species.objects.all()}
        sp_dog = species_map["Perro"]
        sp_cat = species_map["Gato"]
        sp_bird = species_map["Ave"]
        sp_rodent = species_map["Roedor / Conejo"]
        sp_exotic = species_map["Reptil / Exótico"]

        owners_seed = [
            ("María Elena López", "04123456-7", "7812-3456", "2210-1100", "maria.lopez@ejemplo.sv", "Col. Escalón, San Salvador", True),
            ("Roberto Carlos Hernández", "03876543-2", "7923-4567", "", "roberto.h@ejemplo.sv", "Santa Tecla, Residencial Los Pinos", True),
            ("Andrea Sofía Rivas", "", "7734-5678", "7734-0001", "andrea.rivas@ejemplo.sv", "Antiguo Cuscatlán, Calle El Pedregal", True),
            ("José Manuel Castro", "05234567-8", "7645-6789", "", "", "Mejicanos, Col. Zacamil", True),
            ("Claudia Beatriz Torres", "", "7556-7890", "", "claudia.t@ejemplo.sv", "Soyapango, Urb. Prados", True),
            ("Fernando José Morales", "02987654-1", "7467-8901", "", "", "Col. San Benito, San Salvador", True),
            ("Gabriela Alejandra Flores", "", "7378-9012", "", "gaby.flores@ejemplo.sv", "Col. Miramonte, San Salvador", True),
            ("Luis Ernesto Vásquez", "01876543-9", "7289-0123", "", "", "Lourdes Colón, La Libertad", True),
            ("Karla Patricia Méndez", "", "7190-1234", "2290-4455", "karla.m@ejemplo.sv", "Col. Médica, San Salvador", True),
            ("Diego Armando Zelaya", "04765432-0", "7001-2345", "", "", "Ciudad Merliot", True),
            ("Valeria Nicole Portillo", "", "7811-2233", "", "", "Zaragoza, La Libertad", True),
            ("Mauricio Antonio Mejía", "03654321-4", "7922-3344", "", "mauricio@ejemplo.sv", "Col. Flor Blanca", True),
            ("Patricia Elizabeth Alvarado", "", "7733-4455", "", "", "Col. Layco, San Salvador", True),
            ("Óscar René Guevara", "02543210-6", "7644-5566", "", "", "Ayutuxtepeque", True),
            ("Daniela Stephanie Ortiz", "", "7555-6677", "", "dani.ortiz@ejemplo.sv", "Nuevo Cuscatlán", True),
            ("Ricardo Javier Aguilar", "01432109-5", "7466-7788", "", "", "San Marcos, San Salvador", True),
            ("Ximena Isabel Domínguez", "", "7377-8899", "", "", "Col. Centroamérica", True),
            ("Héctor Armando Sibrián", "04321098-3", "7288-9900", "", "", "Cliente antiguo inactivo", False),
        ]

        owners = []
        for idx, (name, doc, tel, tel2, email, addr, active) in enumerate(owners_seed):
            o = Owner.objects.create(
                full_name=name,
                document_id=doc or None,
                phone_whatsapp=tel,
                secondary_phone=tel2,
                email=email,
                address=addr,
                notes="Cliente frecuente" if idx % 3 == 0 else "",
                is_active=active,
            )
            owners.append(o)

        pets_seed = [
            (0, "Max", sp_dog, "Golden Retriever", "M", "NEUTERED", today - timedelta(days=950), "", "Dorado", "CHIP-9001", Decimal("28.50"), False),
            (0, "Luna", sp_cat, "Siamés", "F", "NEUTERED", today - timedelta(days=610), "", "Crema y café", "CHIP-9002", Decimal("4.20"), False),
            (1, "Rocky", sp_dog, "Bulldog Francés", "M", "INTACT", today - timedelta(days=480), "", "Atigrado", "", Decimal("12.40"), False),
            (1, "Kira", sp_dog, "Pastor Alemán", "F", "NEUTERED", today - timedelta(days=1200), "", "Negro y fuego", "CHIP-9003", Decimal("31.00"), False),
            (2, "Michi", sp_cat, "Europeo Común", "M", "NEUTERED", None, "Aprox. 2 años", "Naranja rayado", "", Decimal("4.80"), False),
            (2, "Nube", sp_rodent, "Conejo Cabeza de León", "F", "INTACT", today - timedelta(days=300), "", "Blanco", "", Decimal("1.65"), False),
            (3, "Toby", sp_dog, "Beagle", "M", "INTACT", today - timedelta(days=820), "", "Tricolor", "CHIP-9004", Decimal("13.20"), False),
            (4, "Coco", sp_dog, "Poodle Toy", "M", "NEUTERED", today - timedelta(days=1600), "", "Blanco", "", Decimal("5.40"), False),
            (4, "Perla", sp_cat, "Persa", "F", "NEUTERED", today - timedelta(days=740), "", "Blanco humo", "", Decimal("3.90"), False),
            (5, "Zeus", sp_dog, "Rottweiler", "M", "INTACT", today - timedelta(days=1100), "", "Negro y marrón", "CHIP-9005", Decimal("42.00"), False),
            (6, "Pelusa", sp_cat, "Angora", "F", "NEUTERED", today - timedelta(days=520), "", "Gris", "", Decimal("4.10"), False),
            (6, "Kiwi", sp_bird, "Periquito Australiano", "U", "UNKNOWN", None, "Aprox. 1 año", "Verde y amarillo", "", Decimal("0.04"), False),
            (7, "Bruno", sp_dog, "Schnauzer", "M", "NEUTERED", today - timedelta(days=1400), "", "Sal y pimienta", "", Decimal("8.90"), False),
            (8, "Nala", sp_cat, "Mestizo", "F", "INTACT", today - timedelta(days=210), "", "Carey", "", Decimal("2.80"), False),
            (8, "Boby", sp_dog, "Chihuahua", "M", "INTACT", today - timedelta(days=2100), "", "Café claro", "", Decimal("2.95"), False),
            (9, "Thor", sp_dog, "Husky Siberiano", "M", "INTACT", today - timedelta(days=780), "", "Gris y blanco", "CHIP-9006", Decimal("25.30"), False),
            (10, "Miel", sp_dog, "Cocker Spaniel", "F", "NEUTERED", today - timedelta(days=1050), "", "Dorado", "", Decimal("11.70"), False),
            (11, "Simba", sp_cat, "Bengalí", "M", "NEUTERED", today - timedelta(days=430), "", "Manchado", "", Decimal("5.10"), False),
            (12, "Lola", sp_dog, "Dachshund", "F", "NEUTERED", today - timedelta(days=900), "", "Chocolate", "", Decimal("6.80"), False),
            (13, "Rango", sp_exotic, "Iguana Verde", "M", "UNKNOWN", None, "Aprox. 3 años", "Verde esmeralda", "", Decimal("2.40"), False),
            (14, "Canela", sp_dog, "Mestizo", "F", "NEUTERED", today - timedelta(days=120), "", "Canela", "", Decimal("4.50"), False),
            (14, "Paco", sp_bird, "Ninfa", "M", "UNKNOWN", None, "Aprox. 1.5 años", "Gris con mejillas naranjas", "", Decimal("0.09"), False),
            (15, "Duke", sp_dog, "Bóxer", "M", "INTACT", today - timedelta(days=1320), "", "Leonado", "", Decimal("29.40"), False),
            (15, "Mora", sp_cat, "Mestizo", "F", "NEUTERED", today - timedelta(days=640), "", "Negro", "", Decimal("3.75"), False),
            (16, "Tyson", sp_dog, "Pitbull", "M", "NEUTERED", today - timedelta(days=880), "", "Gris blue", "", Decimal("27.00"), False),
            (16, "Copito", sp_rodent, "Hámster Sirio", "M", "UNKNOWN", None, "8 meses", "Blanco y beige", "", Decimal("0.14"), False),
            (0, "Chester", sp_dog, "Labrador", "M", "NEUTERED", today - timedelta(days=4200), "", "Negro", "", Decimal("30.00"), True),
            (17, "Antiguo", sp_dog, "Mestizo", "M", "INTACT", None, "Adulto", "Café", "", Decimal("15.00"), False),
        ]

        pets = []
        for o_idx, p_name, sp, breed, sex, repro, bdate, age_note, color, chip, weight, deceased in pets_seed:
            p = Pet.objects.create(
                owner=owners[o_idx],
                name=p_name,
                species=sp,
                breed=breed,
                sex=sex,
                reproductive_status=repro,
                birth_date=bdate,
                estimated_age_notes=age_note,
                color_markings=color,
                microchip=chip,
                current_weight_kg=weight,
                is_deceased=deceased,
                is_active=owners[o_idx].is_active,
            )
            pets.append(p)

        # Alertas críticas
        alerts_seed = [
            (pets[9], PetAlert.Severity.DANGER, "Muerde / Agresivo", "Usar bozal talla XL antes de manipular", True),
            (pets[24], PetAlert.Severity.DANGER, "Muy reactivo con otros perros", "Ingresar directo a consultorio", True),
            (pets[2], PetAlert.Severity.DANGER, "Alérgico a Penicilina", "No administrar betalactámicos", True),
            (pets[14], PetAlert.Severity.DANGER, "Soplo cardíaco grado II", "Evitar estrés excesivo y sedación profunda", True),
            (pets[0], PetAlert.Severity.WARNING, "Estómago sensible", "Solo dieta gastrointestinal", True),
            (pets[1], PetAlert.Severity.WARNING, "Se estresa en transporte", "Atender rápido en sala felina", True),
            (pets[7], PetAlert.Severity.INFO, "Dieta hipoalergénica", "No dar premios con pollo", True),
            (pets[16], PetAlert.Severity.WARNING, "Otitis crónica", "Secar bien oídos después del baño", True),
            (pets[19], PetAlert.Severity.INFO, "Especie exótica", "Requiere lámpara térmica", True),
            (pets[6], PetAlert.Severity.DANGER, "Alergia a dipirona", "Usar alternativa analgésica", True),
            (pets[3], PetAlert.Severity.WARNING, "Revisión sutura previa", "Ya cicatrizó correctamente", False),
            (pets[10], PetAlert.Severity.INFO, "Control de peso completado", "Alcanzó peso ideal", False),
        ]
        for pet_obj, sev, lbl, note, active in alerts_seed:
            PetAlert.objects.create(
                pet=pet_obj,
                severity=sev,
                label=lbl,
                notes=note,
                is_active=active,
                created_by=dr_carlos,
            )

        # 3. Catálogo Unificado (Productos, Granel, Farmacia/Caducidad y Servicios)
        cats = {c.name: c for c in Category.objects.all()}

        # Servicios (7)
        srv_consult_gen = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.SERVICE,
            sku_barcode="SRV-CONS-GEN",
            name="Consulta Médica General",
            category=cats["Consultas Médicas"],
            unit_label="Servicio",
            sale_price=Decimal("15.00"),
        )
        srv_consult_esp = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.SERVICE,
            sku_barcode="SRV-CONS-ESP",
            name="Consulta Urgencia / Especialidad",
            category=cats["Consultas Médicas"],
            unit_label="Servicio",
            sale_price=Decimal("25.00"),
        )
        srv_groom_s = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.SERVICE,
            sku_barcode="SRV-SPA-PEQ",
            name="Baño y Peluquería Perro Pequeño",
            category=cats["Peluquería y Estética"],
            unit_label="Servicio",
            sale_price=Decimal("14.00"),
        )
        srv_groom_m = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.SERVICE,
            sku_barcode="SRV-SPA-MED",
            name="Baño y Peluquería Perro Mediano",
            category=cats["Peluquería y Estética"],
            unit_label="Servicio",
            sale_price=Decimal("18.00"),
        )
        srv_groom_l = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.SERVICE,
            sku_barcode="SRV-SPA-GDE",
            name="Baño Medicado Perro Grande",
            category=cats["Peluquería y Estética"],
            unit_label="Servicio",
            sale_price=Decimal("25.00"),
        )
        srv_nails = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.SERVICE,
            sku_barcode="SRV-UNAS",
            name="Corte de Uñas y Limpieza de Oídos",
            category=cats["Peluquería y Estética"],
            unit_label="Servicio",
            sale_price=Decimal("6.00"),
        )
        srv_castration = CatalogItem.objects.create(
            item_type=CatalogItem.ItemType.SERVICE,
            sku_barcode="SRV-CIR-EST",
            name="Esterilización Quirúrgica Felina",
            category=cats["Cirugía y Procedimientos"],
            unit_label="Servicio",
            sale_price=Decimal("45.00"),
        )

        # Productos (17: granel, farmacia con semáforo de vencimiento, exento, accesorios)
        products_spec = [
            ("744100100001", "Croquetas Adulto Premium (Granel)", cats["Alimentos y Snacks"], "kg", True, "2.10", "3.50", False, "45.000", "10.000", "AL-2601", today + timedelta(days=240)),
            ("744100100002", "Croquetas Cachorro Raza Mediana (Granel)", cats["Alimentos y Snacks"], "kg", True, "2.50", "4.25", False, "22.500", "8.000", "AL-2602", today + timedelta(days=200)),
            ("744100100003", "Arena Sanitaria Gato 10 kg", cats["Accesorios e Higiene"], "Saco", False, "6.50", "11.30", False, "14.000", "4.000", "", None),
            ("744100100004", "Alimento Gato Urinary Saco 3 kg", cats["Alimentos y Snacks"], "Saco", False, "16.00", "24.50", False, "3.000", "5.000", "AL-G09", today + timedelta(days=150)),  # Stock bajo
            ("744200100001", "Vacuna Séxtuple Canina", cats["Vacunas y Biológicos"], "Dosis", False, "7.00", "18.00", False, "18.000", "5.000", "VAC-6X-01", today + timedelta(days=18)),  # Crítico <=30d
            ("744200100002", "Vacuna Antirrábica Veterinaria", cats["Vacunas y Biológicos"], "Dosis", False, "4.50", "12.00", False, "24.000", "6.000", "RAB-2026", today + timedelta(days=180)),
            ("744200100003", "Vacuna Triple Felina", cats["Vacunas y Biológicos"], "Dosis", False, "6.80", "16.50", False, "4.000", "5.000", "FEL-3X", today + timedelta(days=42)),  # Alerta <=60d + stock bajo
            ("744200100004", "Desparasitante Oral Tableta (Fraccionable)", cats["Farmacia / Medicamentos"], "Tableta", True, "0.90", "2.50", True, "40.000", "10.000", "DESP-99", today + timedelta(days=300)),  # Exento IVA + granel
            ("744200100005", "Amoxicilina + Ácido Clavulánico 250mg", cats["Farmacia / Medicamentos"], "Tableta", True, "0.45", "1.10", False, "60.000", "15.000", "AMX-50", today + timedelta(days=25)),  # Crítico <=30d
            ("744200100006", "Gotas Óticas Antimicóticas 15mL", cats["Farmacia / Medicamentos"], "Frasco", False, "5.20", "10.50", False, "7.000", "3.000", "OTI-12", today + timedelta(days=50)),  # Alerta <=60d
            ("744200100007", "Meloxicam Inyectable Frasco (Lote Viejo)", cats["Farmacia / Medicamentos"], "Frasco", False, "6.00", "13.00", False, "2.000", "2.000", "MLX-OLD", today - timedelta(days=4)),  # VENCIDO
            ("744200100008", "Pipeta Antipulgas Perro 10-25 kg", cats["Farmacia / Medicamentos"], "Pipeta", False, "5.50", "11.50", False, "2.000", "4.000", "PIP-88", today + timedelta(days=210)),  # Stock bajo
            ("744200100009", "Suero Oral Electrolitos Mascota", cats["Farmacia / Medicamentos"], "Sobre", False, "1.10", "2.75", False, "25.000", "5.000", "SUE-04", today + timedelta(days=320)),
            ("744300100001", "Shampoo Antipulgas 500mL", cats["Accesorios e Higiene"], "Frasco", False, "4.20", "8.50", False, "12.000", "3.000", "", None),
            ("744300100002", "Collar Ajustable Nylon Mediano", cats["Accesorios e Higiene"], "Unidad", False, "3.00", "7.50", False, "15.000", "4.000", "", None),
            ("744300100003", "Juguete Mordedor Hueso Goma", cats["Accesorios e Higiene"], "Unidad", False, "2.80", "6.50", False, "10.000", "3.000", "", None),
            ("744300100004", "Correa Retráctil 5m", cats["Accesorios e Higiene"], "Unidad", False, "6.00", "14.00", False, "8.000", "2.000", "", None),
        ]

        products = {}
        for sku, name, cat, unit, frac, cost, sale, exempt, init_stk, min_stk, batch, exp in products_spec:
            item = CatalogItem.objects.create(
                item_type=CatalogItem.ItemType.PRODUCT,
                sku_barcode=sku,
                name=name,
                category=cat,
                unit_label=unit,
                allow_fractional=frac,
                cost_price=Decimal(cost),
                sale_price=Decimal(sale),
                is_tax_exempt=exempt,
                stock_quantity=Decimal("0.000"),
                min_stock=Decimal(min_stk),
                batch_number=batch,
                expiration_date=exp,
            )
            adjust_stock(
                item_id=item.pk,
                quantity_delta=Decimal(init_stk),
                movement_type=StockMovement.MovementType.PURCHASE_IN,
                user=admin_user,
                reason="Inventario inicial tienda AlfaVet",
                reference="INV-INIT-2026",
                unit_cost=Decimal(cost),
                batch_number=batch,
                expiration_date=exp,
            )
            products[sku] = item

        # Movimientos adicionales manuales en Kardex
        adjust_stock(
            item_id=products["744100100001"].pk,
            quantity_delta=Decimal("-0.500"),
            movement_type=StockMovement.MovementType.ADJUSTMENT_OUT,
            user=admin_user,
            reason="Rotura de bolsa en bodega",
            reference="AJ-001",
        )
        adjust_stock(
            item_id=products["744200100007"].pk,
            quantity_delta=Decimal("-1.000"),
            movement_type=StockMovement.MovementType.EXPIRED_LOSS,
            user=admin_user,
            reason="Baja de frasco vencido",
            reference="CAD-001",
        )

        # 4. Citas Pasadas, de HOY (todos los estados) y Futuras
        def dt_at(day_offset: int, hour: int, minute: int = 0) -> datetime:
            d = today + timedelta(days=day_offset)
            return timezone.make_aware(datetime.combine(d, time(hour, minute)), tz)

        # Pasadas
        past_appts = []
        past_specs = [
            (pets[0], dr_carlos, Appointment.AppointmentType.CONSULTATION, -20, 9, Appointment.Status.COMPLETED, "Chequeo digestivo"),
            (pets[0], dr_carlos, Appointment.AppointmentType.FOLLOW_UP, -12, 10, Appointment.Status.COMPLETED, "Control de peso y dieta"),
            (pets[0], dra_sofia, Appointment.AppointmentType.VACCINATION, -5, 11, Appointment.Status.COMPLETED, "Refuerzo anual"),
            (pets[1], dra_sofia, Appointment.AppointmentType.CONSULTATION, -18, 14, Appointment.Status.COMPLETED, "Revisión felina"),
            (pets[1], dra_sofia, Appointment.AppointmentType.SURGERY, -8, 9, Appointment.Status.COMPLETED, "Limpieza dental"),
            (pets[2], dr_carlos, Appointment.AppointmentType.CONSULTATION, -10, 15, Appointment.Status.COMPLETED, "Alergia cutánea"),
            (pets[7], cajero_ana, Appointment.AppointmentType.GROOMING, -4, 10, Appointment.Status.COMPLETED, "Baño y corte"),
            (pets[4], dra_sofia, Appointment.AppointmentType.CONSULTATION, -3, 16, Appointment.Status.CANCELLED, "Tutor reprogramó"),
            (pets[6], dr_carlos, Appointment.AppointmentType.VACCINATION, -2, 11, Appointment.Status.NO_SHOW, "No asistió a cita"),
            (pets[12], dr_carlos, Appointment.AppointmentType.CONSULTATION, -1, 14, Appointment.Status.COMPLETED, "Dolor articular"),
        ]
        for p_obj, staff, a_type, d_off, hr, st, rsn in past_specs:
            s_dt = dt_at(d_off, hr)
            a = Appointment.objects.create(
                pet=p_obj,
                assigned_to=staff,
                appointment_type=a_type,
                start_datetime=s_dt,
                end_datetime=s_dt + timedelta(minutes=30),
                status=st,
                reason=rsn,
                created_by=cajero_ana,
            )
            past_appts.append(a)

        # Citas de HOY (9 citas cubriendo todos los estados en Sala de Espera)
        today_specs = [
            (pets[3], dr_carlos, Appointment.AppointmentType.CONSULTATION, 8, 30, Appointment.Status.COMPLETED, False, "Revisión general temprana"),
            (pets[16], cajero_ana, Appointment.AppointmentType.GROOMING, 9, 30, Appointment.Status.TO_BILL, False, "Baño medicado y corte de uñas"),
            (pets[2], dr_carlos, Appointment.AppointmentType.CONSULTATION, 10, 0, Appointment.Status.TO_BILL, False, "Seguimiento dermatitis"),
            (pets[14], dra_sofia, Appointment.AppointmentType.CONSULTATION, 10, 30, Appointment.Status.IN_PROGRESS, False, "Control cardíaco"),
            (pets[0], dr_carlos, Appointment.AppointmentType.CONSULTATION, 11, 0, Appointment.Status.WAITING, False, "Control trimestral de peso"),
            (pets[9], dr_carlos, Appointment.AppointmentType.EMERGENCY, 11, 15, Appointment.Status.WAITING, True, "Herida leve en pata (Walk-in)"),
            (pets[7], cajero_ana, Appointment.AppointmentType.GROOMING, 11, 30, Appointment.Status.WAITING, False, "Peluquería completa perro pequeño"),
            (pets[10], dra_sofia, Appointment.AppointmentType.VACCINATION, 14, 0, Appointment.Status.SCHEDULED, False, "Refuerzo Triple Felina"),
            (pets[18], dr_carlos, Appointment.AppointmentType.CONSULTATION, 15, 30, Appointment.Status.SCHEDULED, False, "Evaluación de columna"),
        ]
        today_appts = []
        for p_obj, staff, a_type, hr, mn, st, walk_in, rsn in today_specs:
            s_dt = dt_at(0, hr, mn)
            a = Appointment.objects.create(
                pet=p_obj,
                assigned_to=staff,
                appointment_type=a_type,
                start_datetime=s_dt,
                end_datetime=s_dt + timedelta(minutes=30),
                status=st,
                is_walk_in=walk_in,
                reason=rsn,
                checked_in_at=s_dt if st in {Appointment.Status.WAITING, Appointment.Status.IN_PROGRESS, Appointment.Status.TO_BILL, Appointment.Status.COMPLETED} else None,
                started_at=s_dt if st in {Appointment.Status.IN_PROGRESS, Appointment.Status.TO_BILL, Appointment.Status.COMPLETED} else None,
                completed_at=s_dt + timedelta(minutes=25) if st == Appointment.Status.COMPLETED else None,
                created_by=cajero_ana,
            )
            today_appts.append(a)

        # Citas Futuras (7 para FullCalendar + Bandeja WhatsApp)
        future_specs = [
            (pets[4], dra_sofia, Appointment.AppointmentType.VACCINATION, 1, 9, 0, "Vacuna antirrábica"),
            (pets[11], dra_sofia, Appointment.AppointmentType.CONSULTATION, 1, 10, 30, "Revisión plumaje y pico"),
            (pets[13], dr_carlos, Appointment.AppointmentType.SURGERY, 1, 14, 0, "Esterilización felina"),
            (pets[15], cajero_ana, Appointment.AppointmentType.GROOMING, 2, 10, 0, "Baño y deslanado Husky"),
            (pets[20], dr_carlos, Appointment.AppointmentType.VACCINATION, 3, 11, 0, "Segunda dosis cachorro"),
            (pets[22], dr_carlos, Appointment.AppointmentType.FOLLOW_UP, 4, 15, 0, "Retiro de puntos"),
            (pets[24], cajero_ana, Appointment.AppointmentType.GROOMING, 5, 9, 30, "Baño medicado Pitbull"),
        ]
        for p_obj, staff, a_type, d_off, hr, mn, rsn in future_specs:
            s_dt = dt_at(d_off, hr, mn)
            Appointment.objects.create(
                pet=p_obj,
                assigned_to=staff,
                appointment_type=a_type,
                start_datetime=s_dt,
                end_datetime=s_dt + timedelta(minutes=40),
                status=Appointment.Status.SCHEDULED,
                reason=rsn,
                created_by=cajero_ana,
            )

        # 5. Consultas SOAP (con curva de peso histórica para Max y Luna)
        max_weights = [
            (-90, Decimal("25.80"), "Control cachorro-joven", "Buen estado general", "Dieta cachorro"),
            (-20, Decimal("27.10"), "Vómitos ocasionales", "Gastritis leve", "Dieta blanda 3 días"),
            (-12, Decimal("27.90"), "Control digestivo", "Recuperado sin síntomas", "Continuar alimento adulto"),
            (-5, Decimal("28.50"), "Chequeo anual y vacuna", "Excelente condición corporal 3/5", "Mantener ejercicio diario"),
        ]
        max_consultations = []
        for idx, (d_off, wt, subj, assess, rx) in enumerate(max_weights):
            appt_link = past_appts[idx - 1] if idx > 0 else None
            c = Consultation.objects.create(
                pet=pets[0],
                appointment=appt_link,
                vet=dr_carlos,
                consultation_date=dt_at(d_off, 10),
                weight_kg=wt,
                temperature_c=Decimal("38.5"),
                heart_rate=92,
                respiratory_rate=22,
                body_condition="3/5 Ideal",
                subjective=subj,
                objective="Mucosas rosadas, hidratación normal, auscultación cardiopulmonar limpia.",
                assessment=assess,
                plan_internal="Aplicación preventiva / seguimiento interno.",
                prescription_text=rx,
            )
            max_consultations.append(c)

        luna_weights = [
            (-60, Decimal("3.80"), "Control felino inicial", "Sana"),
            (-18, Decimal("4.05"), "Estornudos leves", "Rinitis leve"),
            (-8, Decimal("4.20"), "Limpieza dental", "Sarro grado I removido"),
        ]
        for idx, (d_off, wt, subj, assess) in enumerate(luna_weights):
            appt_link = past_appts[3] if idx == 1 else (past_appts[4] if idx == 2 else None)
            Consultation.objects.create(
                pet=pets[1],
                appointment=appt_link,
                vet=dra_sofia,
                consultation_date=dt_at(d_off, 14),
                weight_kg=wt,
                temperature_c=Decimal("38.6"),
                heart_rate=140,
                respiratory_rate=28,
                body_condition="3/5 Ideal",
                subjective=subj,
                objective="Paciente dócil, ganglios normales.",
                assessment=assess,
                plan_internal="Manejo ambulatorio.",
                prescription_text="Limpieza bucal preventiva con gel enzimático 2 veces por semana.",
            )

        # Consultas adicionales para variedad
        cons_rocky_today = Consultation.objects.create(
            pet=pets[2],
            appointment=today_appts[2],
            vet=dr_carlos,
            consultation_date=dt_at(0, 10, 5),
            weight_kg=Decimal("12.40"),
            temperature_c=Decimal("38.8"),
            heart_rate=104,
            respiratory_rate=26,
            body_condition="3/5",
            subjective="Prurito en patas y orejas tras cambio de alimento.",
            objective="Eritema interdigital leve; conducto auditivo con secreción moderada.",
            assessment="Dermatitis alérgica + otitis externa leve",
            plan_internal="Limpieza ótica en consultorio. Recordar alergia a Penicilina.",
            prescription_text="Aplicar Gotas Óticas Antimicóticas 3 gotas cada 12 horas por 7 días.\nEvitar pollo.",
            next_control_date=today + timedelta(days=7),
        )
        cons_boby_today = Consultation.objects.create(
            pet=pets[14],
            appointment=today_appts[3],
            vet=dra_sofia,
            consultation_date=dt_at(0, 10, 35),
            weight_kg=Decimal("2.95"),
            temperature_c=Decimal("38.4"),
            heart_rate=128,
            respiratory_rate=24,
            body_condition="3/5",
            subjective="Control de rutina por soplo cardíaco.",
            objective="Mucosas rosadas, sin cianosis, tos ausente.",
            assessment="Cardiopatía estable",
            plan_internal="Continuar monitoreo sin sedantes.",
            prescription_text="Mantener reposo moderado en horas de calor.",
            next_control_date=today + timedelta(days=30),
        )

        # Más consultas pasadas hasta completar 18
        extra_consult_pets = [pets[3], pets[4], pets[5], pets[6], pets[7], pets[8], pets[10], pets[12], pets[15]]
        for idx, p_obj in enumerate(extra_consult_pets):
            Consultation.objects.create(
                pet=p_obj,
                vet=dr_carlos if idx % 2 == 0 else dra_sofia,
                consultation_date=dt_at(-(15 + idx * 3), 11),
                weight_kg=p_obj.current_weight_kg,
                temperature_c=Decimal("38.5"),
                subjective=f"Chequeo general preventivo #{idx + 1}",
                objective="Constantes dentro de rango normal.",
                assessment="Paciente sano",
                prescription_text="Continuar alimentación balanceada y agua fresca.",
            )

        # 6. Carnet Preventivo (Vencidos, Próximos 2-6 días para WhatsApp y Al día)
        preventive_specs = [
            # Vencidos (OVERDUE)
            (pets[2], PreventiveRecord.RecordType.VACCINE, products["744200100001"], "1 mL SC", -370, -5),
            (pets[6], PreventiveRecord.RecordType.DEWORMING, products["744200100004"], "1.5 Tab", -100, -10),
            (pets[13], PreventiveRecord.RecordType.VACCINE, products["744200100003"], "1 mL SC", -368, -3),
            # Próximos 2-6 días (DUE_SOON -> Bandeja WhatsApp)
            (pets[0], PreventiveRecord.RecordType.VACCINE, products["744200100002"], "1 mL SC", -363, 2),
            (pets[7], PreventiveRecord.RecordType.DEWORMING, products["744200100004"], "1 Tab", -87, 3),
            (pets[16], PreventiveRecord.RecordType.FLEA_TICK, products["744200100008"], "1 Pipeta", -26, 4),
            (pets[20], PreventiveRecord.RecordType.VACCINE, products["744200100001"], "1 mL SC", -25, 5),
            # Al día (UPCOMING)
            (pets[1], PreventiveRecord.RecordType.VACCINE, products["744200100003"], "1 mL SC", -30, 335),
            (pets[3], PreventiveRecord.RecordType.VACCINE, products["744200100001"], "1 mL SC", -45, 320),
            (pets[4], PreventiveRecord.RecordType.DEWORMING, products["744200100004"], "0.5 Tab", -15, 75),
            (pets[8], PreventiveRecord.RecordType.VACCINE, products["744200100002"], "1 mL SC", -60, 305),
            (pets[9], PreventiveRecord.RecordType.VACCINE, products["744200100001"], "1 mL SC", -120, 245),
            (pets[10], PreventiveRecord.RecordType.DEWORMING, products["744200100004"], "0.5 Tab", -20, 70),
            (pets[12], PreventiveRecord.RecordType.FLEA_TICK, products["744200100008"], "1 Pipeta", -5, 25),
            (pets[15], PreventiveRecord.RecordType.VACCINE, products["744200100002"], "1 mL SC", -90, 275),
            (pets[22], PreventiveRecord.RecordType.VACCINE, products["744200100001"], "1 mL SC", -10, 355),
        ]
        for p_obj, r_type, item_obj, dose, app_off, due_off in preventive_specs:
            PreventiveRecord.objects.create(
                pet=p_obj,
                record_type=r_type,
                catalog_item=item_obj,
                dose=dose,
                weight_at_application=p_obj.current_weight_kg,
                applied_date=today + timedelta(days=app_off),
                next_due_date=today + timedelta(days=due_off),
                applied_by=dr_carlos,
            )

        # 7. Turnos de Caja Pasados Cerrados + Ventas Históricas del Mes (para Reporte Financiero)
        historical_days = [-10, -5, -2]
        for day_idx, d_off in enumerate(historical_days):
            sess = open_cash_session(cajero_ana, Decimal("40.00"))
            s1 = complete_sale(
                cajero_ana,
                items_data=[
                    {"catalog_item_id": srv_consult_gen.pk, "quantity": "1"},
                    {"catalog_item_id": products["744100100001"].pk, "quantity": "2.500"},
                ],
                payments_data=[{"method": SalePayment.Method.CASH, "amount": "25.00"}],
                owner=owners[day_idx],
            )
            s2 = complete_sale(
                cajero_ana,
                items_data=[
                    {"catalog_item_id": srv_groom_m.pk, "quantity": "1"},
                    {"catalog_item_id": products["744300100001"].pk, "quantity": "1"},
                ],
                payments_data=[
                    {"method": SalePayment.Method.CARD, "amount": "20.00", "reference": f"BATCH-{day_idx+1}"},
                    {"method": SalePayment.Method.CASH, "amount": "6.50"},
                ],
                owner=owners[day_idx + 4],
            )
            s3 = complete_sale(
                cajero_ana,
                items_data=[
                    {"catalog_item_id": products["744200100004"].pk, "quantity": "2.000"},
                    {"catalog_item_id": products["744300100003"].pk, "quantity": "1"},
                ],
                payments_data=[{"method": SalePayment.Method.TRANSFER, "amount": "11.50", "reference": f"TRF-10{day_idx}"}],
                owner=None,  # Cliente de Mostrador
            )
            register_cash_movement(sess, CashMovement.MovementType.CASH_OUT, Decimal("4.00"), "Compra bolsas despacho", cajero_ana)
            summary = sess.calculate_summary()
            closed = close_cash_session(
                sess,
                cajero_ana,
                counted_cash=summary["expected_cash"],
                closing_notes="Cuadre exacto de turno",
            )

            # Ajustar fechas históricas para poblar el reporte del mes
            hist_open = dt_at(d_off, 8, 0)
            hist_close = dt_at(d_off, 18, 0)
            CashRegisterSession.objects.filter(pk=closed.pk).update(opened_at=hist_open, closed_at=hist_close)
            Sale.objects.filter(pk=s1.pk).update(created_at=dt_at(d_off, 10, 15))
            Sale.objects.filter(pk=s2.pk).update(created_at=dt_at(d_off, 14, 20))
            Sale.objects.filter(pk=s3.pk).update(created_at=dt_at(d_off, 16, 45))

        # 8. Sesión de Caja ABIERTA HOY + Ventas del Día + 1 Venta Anulada + Órdenes Cobradas
        if get_open_cash_session() is None:
            today_session = open_cash_session(cajero_ana, Decimal("50.00"))
        else:
            today_session = get_open_cash_session()

        register_cash_movement(today_session, CashMovement.MovementType.CASH_OUT, Decimal("3.50"), "Garrafón de agua clínica", cajero_ana)

        # Órdenes clínicas previas ya cobradas (PAID)
        for idx, cons_obj in enumerate([max_consultations[2], max_consultations[3]]):
            ord_paid = save_consultation_charge_order(
                cons_obj,
                items_data=[
                    {"catalog_item_id": srv_consult_gen.pk, "quantity": "1"},
                    {"catalog_item_id": products["744200100001"].pk, "quantity": "1"},
                ],
                user=dr_carlos,
                notes="Consulta y vacuna cobrada",
            )
            complete_sale(
                cajero_ana,
                items_data=[
                    {"catalog_item_id": srv_consult_gen.pk, "quantity": "1"},
                    {"catalog_item_id": products["744200100001"].pk, "quantity": "1"},
                ],
                payments_data=[{"method": SalePayment.Method.CARD if idx else SalePayment.Method.CASH, "amount": "33.00"}],
                owner=cons_obj.pet.owner,
                charge_order_id=ord_paid.pk,
            )

        # Ventas directas de hoy (mostrador, QR, granel, descuento, y 1 anulada)
        complete_sale(
            cajero_ana,
            items_data=[
                {"catalog_item_id": products["744100100002"].pk, "quantity": "1.750"},
                {"catalog_item_id": products["744300100002"].pk, "quantity": "1"},
            ],
            payments_data=[{"method": SalePayment.Method.QR, "amount": "14.94", "reference": "QR-SV-882"}],
            owner=owners[6],
        )
        complete_sale(
            cajero_ana,
            items_data=[
                {"catalog_item_id": products["744300100004"].pk, "quantity": "1"},
                {"catalog_item_id": products["744200100009"].pk, "quantity": "2"},
            ],
            payments_data=[{"method": SalePayment.Method.CASH, "amount": "20.00"}],
            global_discount=Decimal("1.50"),
            owner=None,
        )
        sale_to_void = complete_sale(
            cajero_ana,
            items_data=[{"catalog_item_id": products["744100100003"].pk, "quantity": "1"}],
            payments_data=[{"method": SalePayment.Method.CASH, "amount": "11.30"}],
            owner=owners[8],
        )
        void_sale(sale_to_void, admin_user, "Cliente cambió de presentación antes de retirar")

        # 9. Órdenes Pendientes de Cobro (3 listas para probar en el POS ahora mismo!)
        save_consultation_charge_order(
            cons_rocky_today,
            items_data=[
                {"catalog_item_id": srv_consult_gen.pk, "quantity": "1"},
                {"catalog_item_id": products["744200100006"].pk, "quantity": "1", "is_already_dispensed": False},
                {"catalog_item_id": products["744100100001"].pk, "quantity": "1.500", "is_already_dispensed": False},
            ],
            user=dr_carlos,
            notes="Consulta + gotas óticas + 1.5 kg alimento sensible",
        )
        save_consultation_charge_order(
            cons_boby_today,
            items_data=[
                {"catalog_item_id": srv_consult_esp.pk, "quantity": "1"},
                {"catalog_item_id": products["744200100004"].pk, "quantity": "0.500", "is_already_dispensed": True},
            ],
            user=dra_sofia,
            notes="Control cardiológico + media tableta aplicada",
        )
        create_appointment_charge_order(
            today_appts[1],  # Grooming de Miel
            items_data=[
                {"catalog_item_id": srv_groom_m.pk, "quantity": "1"},
                {"catalog_item_id": srv_nails.pk, "quantity": "1"},
            ],
            user=cajero_ana,
            notes="Baño medicado + corte de uñas listo para cobrar",
        )

        # 1 orden anulada para historial
        cancelled_order = ChargeOrder.objects.create(
            pet=pets[12],
            owner=pets[12].owner,
            status=ChargeOrder.Status.CANCELLED,
            notes="Orden de prueba anulada",
            created_by=dr_carlos,
        )
        cancelled_order.items.create(
            catalog_item=srv_consult_gen,
            description=srv_consult_gen.name,
            quantity=Decimal("1.000"),
            unit_price=srv_consult_gen.sale_price,
        )

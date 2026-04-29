import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from reservations.models import Chambre, CustomUser, Hotel, Reservation


class Command(BaseCommand):
    help = "Alimente la base avec des donnees de demo sur 4+ mois."

    def add_arguments(self, parser):
        parser.add_argument(
            "--months",
            type=int,
            default=4,
            help="Nombre de mois d'historique (minimum 4).",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=42,
            help="Graine random pour des donnees reproductibles.",
        )

    def handle(self, *args, **options):
        months = max(4, options["months"])
        random.seed(options["seed"])

        self.stdout.write(self.style.WARNING("Creation des utilisateurs..."))
        admin = self._upsert_user(
            username="admin",
            email="admin@example.com",
            first_name="Admin",
            last_name="System",
            role=CustomUser.Role.ADMIN,
            password="admin123",
            is_staff=True,
        )
        managers = [
            self._upsert_user(
                username=f"manager{i}",
                email=f"manager{i}@example.com",
                first_name=f"Manager{i}",
                last_name="Hotel",
                role=CustomUser.Role.MANAGER,
                password=f"manager{i}123",
                is_staff=False,
            )
            for i in range(1, 4)
        ]
        clients = [
            self._upsert_user(
                username=f"client{i}",
                email=f"client{i}@example.com",
                first_name=f"Client{i}",
                last_name="Demo",
                role=CustomUser.Role.CLIENT,
                password=f"client{i}123",
                is_staff=False,
            )
            for i in range(1, 13)
        ]
        self.stdout.write(self.style.SUCCESS("Utilisateurs prets."))

        self.stdout.write(self.style.WARNING("Creation des hotels/chambres..."))
        hotel_specs = [
            ("Palais Bleu", "Tunis"),
            ("Sable Dore Resort", "Hammamet"),
            ("Atlas Grand Hotel", "Sousse"),
            ("Medina Suites", "Monastir"),
            ("Corail Palace", "Djerba"),
            ("Mirage Bay", "Bizerte"),
        ]

        hotels = []
        for idx, (nom, ville) in enumerate(hotel_specs, start=1):
            hotel, _ = Hotel.objects.get_or_create(
                nom=nom,
                defaults={
                    "ville": ville,
                    "adresse": f"Avenue principale {idx}, {ville}",
                    "description": f"{nom} est un hotel de demonstration.",
                    "telephone": f"+216 70 00{idx:03d}",
                    "email": f"contact{idx}@hotel-demo.tn",
                    "etoiles": random.choice([3, 4, 5]),
                    "manager": managers[(idx - 1) % len(managers)],
                },
            )
            hotel.ville = ville
            hotel.manager = managers[(idx - 1) % len(managers)]
            hotel.save(update_fields=["ville", "manager"])
            hotels.append(hotel)

        room_types = ["simple", "double", "suite", "familiale"]
        for hotel in hotels:
            for n in range(1, 13):
                chambre, _ = Chambre.objects.get_or_create(
                    hotel=hotel,
                    numero=f"{100 + n}",
                    defaults={
                        "type_chambre": random.choice(room_types),
                        "prix_nuit": Decimal(random.choice([120, 150, 180, 220, 260, 320])),
                        "capacite": random.choice([1, 2, 2, 3, 4]),
                        "disponible": True,
                        "description": "Chambre generee automatiquement.",
                    },
                )
                if chambre.prix_nuit <= 0:
                    chambre.prix_nuit = Decimal("120")
                    chambre.save(update_fields=["prix_nuit"])
        self.stdout.write(self.style.SUCCESS("Hotels et chambres prets."))

        self.stdout.write(self.style.WARNING("Generation des reservations..."))
        # Nettoyage des anciennes reservations de demo pour un rerun propre.
        Reservation.objects.all().delete()

        today = timezone.now().date()
        start_date = today - timedelta(days=months * 30)
        end_date = today + timedelta(days=30)
        all_rooms = list(Chambre.objects.select_related("hotel").all())
        status_weights = [
            ("terminee", 35),
            ("annulee", 20),
            ("confirmee", 25),
            ("en_attente", 20),
        ]
        statuses, weights = zip(*status_weights)

        reservations_created = 0
        for _ in range(months * 140):
            chambre = random.choice(all_rooms)
            client = random.choice(clients)
            day_offset = random.randint(0, (end_date - start_date).days)
            d_start = start_date + timedelta(days=day_offset)
            length = random.randint(1, 7)
            d_end = d_start + timedelta(days=length)
            statut = random.choices(statuses, weights=weights, k=1)[0]

            # Evite les conflits pour en_attente/confirmee.
            if statut in ("en_attente", "confirmee"):
                conflict = Reservation.objects.filter(
                    chambre=chambre,
                    statut__in=["en_attente", "confirmee"],
                    date_debut__lt=d_end,
                    date_fin__gt=d_start,
                ).exists()
                if conflict:
                    continue

            reservation = Reservation(
                chambre=chambre,
                client_nom=client.last_name or "Client",
                client_prenom=client.first_name or "Demo",
                client_email=client.email,
                client_telephone=client.phone or "+216 99 000 000",
                date_debut=d_start,
                date_fin=d_end,
                nombre_personnes=min(chambre.capacite, random.randint(1, 4)),
                statut=statut,
                notes="Reservation generee automatiquement pour demo.",
            )
            reservation.prix_total_stocke = reservation.calculer_prix_total()
            reservation.save()
            reservations_created += 1

        self.stdout.write(self.style.SUCCESS(f"Reservations creees: {reservations_created}"))

        self.stdout.write(self.style.SUCCESS("Comptes de test:"))
        self.stdout.write(" - admin / admin123")
        self.stdout.write(" - manager1 / manager1123")
        self.stdout.write(" - manager2 / manager2123")
        self.stdout.write(" - manager3 / manager3123")
        self.stdout.write(" - client1 / client1123")
        self.stdout.write(f"Jeu de donnees genere sur ~{months} mois.")

        # Recalcule etat disponibilite final simple.
        for chambre in all_rooms:
            has_active = Reservation.objects.filter(
                chambre=chambre,
                statut__in=["en_attente", "confirmee"],
            ).exists()
            chambre.disponible = not has_active
            chambre.save(update_fields=["disponible"])

        self.stdout.write(self.style.SUCCESS("Seed termine."))

    def _upsert_user(
        self,
        *,
        username,
        email,
        first_name,
        last_name,
        role,
        password,
        is_staff,
    ):
        user, _ = CustomUser.objects.get_or_create(username=username, defaults={"email": email})
        user.email = email
        user.first_name = first_name
        user.last_name = last_name
        user.role = role
        user.phone = user.phone or "+216 20 000 000"
        user.email_verified = True
        user.is_active = True
        user.is_staff = is_staff or role == CustomUser.Role.ADMIN
        user.set_password(password)
        user.save()
        return user

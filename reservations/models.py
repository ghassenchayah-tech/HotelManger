from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser, UserManager
from django.core.validators import MinValueValidator
from django.db import models


class CustomUserManager(UserManager):
    """Garantit role=admin et email vérifié pour les superutilisateurs."""

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault('role', CustomUser.Role.ADMIN)
        extra_fields.setdefault('email_verified', True)
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        return super().create_superuser(username, email, password, **extra_fields)


class CustomUser(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = 'admin', 'Administrateur'
        MANAGER = 'manager', 'Manager'
        CLIENT = 'client', 'Client'

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CLIENT,
        verbose_name='Rôle',
    )
    phone = models.CharField(max_length=20, blank=True, verbose_name='Téléphone')
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True, verbose_name='Photo de profil')
    email_verified = models.BooleanField(default=False, verbose_name='Email vérifié')

    objects = CustomUserManager()

    class Meta:
        verbose_name = 'Utilisateur'
        verbose_name_plural = 'Utilisateurs'

    def __str__(self):
        return self.username

    def is_admin(self):
        return self.role == self.Role.ADMIN or self.is_superuser

    def is_manager(self):
        return self.role == self.Role.MANAGER

    def is_client(self):
        return self.role == self.Role.CLIENT


class Hotel(models.Model):
    nom = models.CharField(max_length=200, verbose_name="Nom de l'hôtel")
    ville = models.CharField(max_length=100, verbose_name='Ville')
    adresse = models.TextField(verbose_name='Adresse complète')
    description = models.TextField(blank=True, verbose_name='Description')
    telephone = models.CharField(max_length=20, blank=True, verbose_name='Téléphone')
    email = models.EmailField(blank=True, verbose_name='Email')
    etoiles = models.PositiveSmallIntegerField(
        default=3,
        choices=[(i, f"{i} étoile{'s' if i > 1 else ''}") for i in range(1, 6)],
        verbose_name='Classement',
    )
    image = models.ImageField(upload_to='hotels/', blank=True, null=True, verbose_name='Photo')
    date_ajout = models.DateTimeField(auto_now_add=True)
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='hotels_geres',
        verbose_name='Manager assigné',
        limit_choices_to={'role': CustomUser.Role.MANAGER},
    )

    class Meta:
        ordering = ['nom']
        verbose_name = 'Hôtel'
        verbose_name_plural = 'Hôtels'

    def __str__(self):
        return f'{self.nom} - {self.ville}'

    def get_chambres_disponibles(self):
        return self.chambres.filter(disponible=True).count()


class Chambre(models.Model):
    TYPE_CHOICES = [
        ('simple', 'Simple'),
        ('double', 'Double'),
        ('suite', 'Suite'),
        ('familiale', 'Familiale'),
        ('presidentielle', 'Présidentielle'),
    ]

    hotel = models.ForeignKey(Hotel, on_delete=models.CASCADE, related_name='chambres', verbose_name='Hôtel')
    numero = models.CharField(max_length=10, verbose_name='Numéro de chambre')
    type_chambre = models.CharField(
        max_length=20, choices=TYPE_CHOICES, default='double', verbose_name='Type'
    )
    prix_nuit = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        verbose_name='Prix par nuit (TND)',
    )
    capacite = models.PositiveSmallIntegerField(default=2, verbose_name='Capacité (personnes)')
    disponible = models.BooleanField(default=True, verbose_name='Disponible')
    description = models.TextField(blank=True, verbose_name='Description')

    class Meta:
        ordering = ['hotel', 'numero']
        verbose_name = 'Chambre'
        verbose_name_plural = 'Chambres'
        unique_together = ['hotel', 'numero']

    def __str__(self):
        return f'Chambre {self.numero} ({self.get_type_chambre_display()}) - {self.hotel.nom}'


class Reservation(models.Model):
    STATUT_CHOICES = [
        ('en_attente', 'En attente'),
        ('confirmee', 'Confirmée'),
        ('annulee', 'Annulée'),
        ('terminee', 'Terminée'),
    ]

    chambre = models.ForeignKey(
        Chambre, on_delete=models.CASCADE, related_name='reservations', verbose_name='Chambre'
    )
    client_nom = models.CharField(max_length=100, verbose_name='Nom du client')
    client_prenom = models.CharField(max_length=100, verbose_name='Prénom du client')
    client_email = models.EmailField(verbose_name='Email')
    client_telephone = models.CharField(max_length=20, verbose_name='Téléphone')
    date_debut = models.DateField(verbose_name="Date d'arrivée")
    date_fin = models.DateField(verbose_name='Date de départ')
    nombre_personnes = models.PositiveSmallIntegerField(default=1, verbose_name='Nombre de personnes')
    statut = models.CharField(
        max_length=20, choices=STATUT_CHOICES, default='en_attente', verbose_name='Statut'
    )
    notes = models.TextField(blank=True, verbose_name='Notes spéciales')
    prix_total_stocke = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name='Prix total (€)',
    )
    date_creation = models.DateTimeField(auto_now_add=True)
    date_modification = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date_creation']
        verbose_name = 'Réservation'
        verbose_name_plural = 'Réservations'

    def __str__(self):
        return f'Réservation #{self.pk} - {self.client_nom} {self.client_prenom}'

    def duree_sejour(self):
        return (self.date_fin - self.date_debut).days

    def calculer_prix_total(self):
        """Calcule le prix total selon les dates et le prix actuel de la chambre."""
        if self.date_debut and self.date_fin and self.chambre_id:
            duree = (self.date_fin - self.date_debut).days
            if duree > 0:
                return Decimal(duree) * self.chambre.prix_nuit
        return Decimal('0')

    def get_prix_total(self):
        """Retourne le prix stocké, ou le recalcul si absent (fallback)."""
        if self.prix_total_stocke is not None:
            return self.prix_total_stocke
        return self.calculer_prix_total()

    def prix_total(self):
        """Calcul dynamique historique (nuitées × prix chambre actuel)."""
        return self.duree_sejour() * self.chambre.prix_nuit

    def get_statut_badge(self):
        """Classes utilitaires Tailwind pour badges (affichage templates)."""
        badges = {
            'en_attente': 'bg-amber-100 text-amber-800 ring-amber-200',
            'confirmee': 'bg-emerald-100 text-emerald-800 ring-emerald-200',
            'annulee': 'bg-red-100 text-red-800 ring-red-200',
            'terminee': 'bg-slate-100 text-slate-700 ring-slate-200',
        }
        return badges.get(self.statut, 'bg-slate-100 text-slate-600 ring-slate-200')

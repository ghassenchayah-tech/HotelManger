from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.utils.translation import gettext_lazy as _

from .models import CustomUser, Hotel, Chambre, Reservation


@admin.register(CustomUser)
class CustomUserAdmin(DjangoUserAdmin):
    list_display = ('username', 'email', 'first_name', 'last_name', 'role', 'is_staff', 'is_active', 'email_verified')
    list_filter = DjangoUserAdmin.list_filter + ('role', 'email_verified')
    ordering = ('username',)

    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        (_('Informations personnelles'), {'fields': ('first_name', 'last_name', 'email', 'phone', 'avatar')}),
        (_('Rôle et permissions'), {'fields': ('role', 'is_active', 'is_staff', 'is_superuser', 'email_verified', 'groups', 'user_permissions')}),
        (_('Dates importantes'), {'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = (
        (
            None,
            {
                'classes': ('wide',),
                'fields': ('username', 'password1', 'password2', 'role', 'email', 'phone'),
            },
        ),
    )


@admin.register(Hotel)
class HotelAdmin(admin.ModelAdmin):
    list_display = (
        'nom',
        'ville',
        'etoiles',
        'manager',
        'telephone',
        'get_chambres_disponibles',
        'date_ajout',
    )
    list_filter = ('ville', 'etoiles', 'manager')
    search_fields = ('nom', 'ville', 'adresse')
    readonly_fields = ('date_ajout',)
    ordering = ('nom',)


@admin.register(Chambre)
class ChambreAdmin(admin.ModelAdmin):
    list_display = ('numero', 'hotel', 'type_chambre', 'prix_nuit', 'capacite', 'disponible')
    list_filter = ('hotel', 'type_chambre', 'disponible')
    search_fields = ('numero', 'hotel__nom')
    list_editable = ('disponible',)


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = (
        'pk',
        'client_nom',
        'client_prenom',
        'chambre',
        'date_debut',
        'date_fin',
        'statut',
        'date_creation',
    )
    list_filter = ('statut', 'date_debut', 'chambre__hotel')
    search_fields = ('client_nom', 'client_prenom', 'client_email', 'chambre__numero')
    readonly_fields = ('date_creation', 'date_modification')
    list_editable = ('statut',)
    date_hierarchy = 'date_debut'

import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.core import signing
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.contrib import messages
from django.utils.safestring import mark_safe
from django.core.paginator import Paginator
from django.db.models import Q, Count, Min, Exists, OuterRef, Sum, Value
from django.db.models.fields import DecimalField
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from .models import CustomUser, Hotel, Chambre, Reservation
from .forms import (
    HotelForm,
    ChambreForm,
    ReservationForm,
    RechercheForm,
    UtilisateurForm,
    UtilisateurEditForm,
    ClientRegisterForm,
    ResendVerificationForm,
    ClientProfileForm,
    ClientReservationForm,
    ClientPasswordChangeForm,
)
from .permissions import (
    admin_or_manager_required,
    admin_required,
    hotels_queryset_for,
    is_admin,
    is_staff_role,
    manager_required,
    user_can_manage_hotel,
    user_role,
)
from .emails import (
    send_cancellation_email,
    send_new_reservation_alert,
    send_reservation_confirmation,
    send_reservation_status_update,
    send_verification_email,
)

User = get_user_model()
logger = logging.getLogger(__name__)


def _default_after_login(user):
    if user_role(user) == CustomUser.Role.CLIENT:
        return redirect('client_portal')
    if is_admin(user):
        return redirect('dashboard_admin')
    if user_role(user) == CustomUser.Role.MANAGER:
        return redirect('dashboard_manager')
    return redirect('client_portal')


# ─── Authentification ────────────────────────────────────────────────────────


def login_view(request):
    if request.user.is_authenticated:
        nxt = request.GET.get('next') or request.POST.get('next')
        if not nxt:
            nxt = request.session.pop('login_next', None)
        if nxt and url_has_allowed_host_and_scheme(
            nxt,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(nxt)
        return _default_after_login(request.user)
    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            if not user.email_verified:
                messages.warning(
                    request,
                    mark_safe(
                        "Votre email n'est pas encore vérifié. Vérifiez votre boîte mail ou "
                        "<a class=\"underline font-semibold\" href=\"/renvoyer-verification/\">"
                        'demandez un nouveau lien</a>.'
                    ),
                )
                return redirect('resend_verification')
            login(request, user)
            messages.success(request, f'Bienvenue, {user.username} !')
            next_url = (
                request.GET.get('next')
                or request.POST.get('next')
                or request.session.pop('login_next', None)
            )
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            if is_admin(user):
                return redirect('dashboard_admin')
            if user_role(user) == CustomUser.Role.MANAGER:
                return redirect('dashboard_manager')
            return redirect('client_portal')
        messages.error(request, 'Identifiants incorrects.')
    else:
        form = AuthenticationForm()
        n = request.GET.get('next')
        if n and url_has_allowed_host_and_scheme(
            n,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            request.session['login_next'] = n
        else:
            request.session.pop('login_next', None)
    return render(request, 'registration/login.html', {'form': form})


def register(request):
    if request.user.is_authenticated:
        nxt = request.GET.get('next')
        if nxt and user_role(request.user) != CustomUser.Role.CLIENT:
            return redirect(nxt)
        return _default_after_login(request.user)
    if request.method == 'POST':
        form = ClientRegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            try:
                send_verification_email(user, request)
            except Exception as e:
                logger.error('Erreur envoi email vérification %s: %s', user.email, e)
            return redirect('email_sent')
    else:
        form = ClientRegisterForm()
    return render(request, 'register.html', {'form': form})


def verify_email(request, token):
    try:
        data = signing.loads(token, salt='email-verify', max_age=86400)
        user = CustomUser.objects.get(pk=data['user_id'])
        user.is_active = True
        user.email_verified = True
        user.save(update_fields=['is_active', 'email_verified'])
        messages.success(request, 'Votre email a été vérifié. Vous pouvez vous connecter.')
        return redirect('login')
    except signing.SignatureExpired:
        messages.error(
            request,
            'Ce lien a expiré. Demandez un nouveau lien ci-dessous.',
        )
        return redirect('resend_verification')
    except (signing.BadSignature, CustomUser.DoesNotExist, KeyError):
        messages.error(
            request,
            "Lien invalide. Demandez un nouveau lien ci-dessous.",
        )
        return redirect('resend_verification')


def resend_verification(request):
    if request.method == 'POST':
        form = ResendVerificationForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data['email'].lower().strip()
            try:
                user = CustomUser.objects.get(email__iexact=email, email_verified=False)
                send_verification_email(user, request)
            except CustomUser.DoesNotExist:
                pass
            except Exception as e:
                logger.error('Erreur renvoi vérification %s: %s', email, e)
            return redirect('email_sent')
    else:
        form = ResendVerificationForm()
    return render(request, 'resend_verification.html', {'form': form})


def email_sent(request):
    return render(request, 'email_sent.html')


@login_required
def logout_view(request):
    logout(request)
    messages.info(request, 'Vous avez été déconnecté.')
    return redirect('login')


@login_required
def client_portal(request):
    if user_role(request.user) != CustomUser.Role.CLIENT:
        return redirect('hotel_list')
    aujourd_hui = date.today()
    email = request.user.email
    reservations_actives = (
        Reservation.objects.filter(
            client_email=email,
            statut__in=['en_attente', 'confirmee'],
            date_fin__gte=aujourd_hui,
        )
        .select_related('chambre__hotel')
        .order_by('date_debut')
    )
    reservations_historique = (
        Reservation.objects.filter(client_email=email)
        .exclude(pk__in=reservations_actives.values_list('pk', flat=True))
        .select_related('chambre__hotel')
        .order_by('-date_debut')
    )
    paginator = Paginator(reservations_historique, 5)
    page_historique = paginator.get_page(request.GET.get('page_hist'))
    profile_form = ClientProfileForm(instance=request.user)
    return render(
        request,
        'client_portal.html',
        {
            'reservations_actives': reservations_actives,
            'historique': page_historique,
            'user': request.user,
            'profile_form': profile_form,
        },
    )


@login_required
def annuler_reservation_client(request, pk):
    if request.method != 'POST':
        return redirect('client_portal')
    if user_role(request.user) != CustomUser.Role.CLIENT:
        return redirect('hotel_list')
    reservation = get_object_or_404(
        Reservation,
        pk=pk,
        client_email=request.user.email,
        statut='en_attente',
    )
    reservation.statut = 'annulee'
    reservation.save()
    try:
        send_cancellation_email(reservation)
    except Exception as e:
        logger.error('Email annulation réservation %s: %s', reservation.pk, e)
    messages.success(request, 'Votre réservation a bien été annulée.')
    return redirect('client_portal')


@login_required
def update_profile(request):
    if request.method != 'POST':
        return redirect('client_portal')
    if user_role(request.user) != CustomUser.Role.CLIENT:
        return redirect('hotel_list')
    form = ClientProfileForm(request.POST, request.FILES, instance=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, 'Votre profil a été mis à jour.')
    else:
        messages.error(request, 'Erreur lors de la mise à jour du profil.')
    return redirect('client_portal')


@login_required
def change_password_client(request):
    if user_role(request.user) != CustomUser.Role.CLIENT:
        return redirect('hotel_list')
    if request.method == 'POST':
        form = ClientPasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            request.user.set_password(form.cleaned_data['nouveau_mdp'])
            request.user.save()
            update_session_auth_hash(request, request.user)
            messages.success(request, 'Mot de passe modifié avec succès.')
            return redirect('client_portal')
    else:
        form = ClientPasswordChangeForm(request.user)
    return render(request, 'change_password_client.html', {'form': form})


# ─── Accueil public ───────────────────────────────────────────────────────────


def home(request):
    if request.user.is_authenticated:
        if is_staff_role(request.user):
            return redirect('hotel_list')
        if user_role(request.user) == CustomUser.Role.CLIENT:
            return redirect('client_portal')
    hotels_vedette = (
        Hotel.objects.annotate(prix_min=Min('chambres__prix_nuit')).order_by('?')[:6]
    )
    villes = Hotel.objects.values_list('ville', flat=True).distinct().order_by('ville')
    return render(
        request,
        'home.html',
        {'hotels_vedette': hotels_vedette, 'villes': villes},
    )


def hotel_list_public(request):
    q = request.GET.get('q', '').strip()
    ville = request.GET.get('ville', '')
    prix_max = request.GET.get('prix_max', '')
    date_debut = request.GET.get('date_debut', '')
    date_fin = request.GET.get('date_fin', '')
    tri = request.GET.get('tri', 'nom')
    nb_personnes = request.GET.get('nb_personnes', '')

    hotels = Hotel.objects.annotate(prix_min=Min('chambres__prix_nuit'))

    if q:
        hotels = hotels.filter(
            Q(nom__icontains=q) | Q(ville__icontains=q) | Q(adresse__icontains=q)
        )
    if ville:
        hotels = hotels.filter(ville__iexact=ville)
    if prix_max and str(prix_max).isdigit():
        hotels = hotels.filter(prix_min__lte=int(prix_max))

    if date_debut and date_fin:
        try:
            d_debut = datetime.strptime(date_debut, '%Y-%m-%d').date()
            d_fin = datetime.strptime(date_fin, '%Y-%m-%d').date()
            if d_fin > d_debut:
                chambres_bloquees = Chambre.objects.filter(
                    reservations__statut='confirmee',
                    reservations__date_debut__lt=d_fin,
                    reservations__date_fin__gt=d_debut,
                ).values_list('pk', flat=True)
                blocked = list(chambres_bloquees)
                libre = Chambre.objects.filter(hotel_id=OuterRef('pk'))
                if blocked:
                    libre = libre.exclude(pk__in=blocked)
                hotels = hotels.filter(Exists(libre))
        except ValueError:
            pass

    if nb_personnes and str(nb_personnes).isdigit() and int(nb_personnes) > 0:
        hotels = hotels.filter(chambres__capacite__gte=int(nb_personnes)).distinct()

    if tri == 'prix_asc':
        hotels = hotels.order_by('prix_min', 'nom')
    elif tri == 'prix_desc':
        hotels = hotels.order_by('-prix_min', 'nom')
    else:
        hotels = hotels.order_by('nom')

    total = hotels.count()
    paginator = Paginator(hotels, 9)
    page_obj = paginator.get_page(request.GET.get('page'))
    villes_list = Hotel.objects.values_list('ville', flat=True).distinct().order_by('ville')

    return render(
        request,
        'hotel_list_public.html',
        {
            'hotels': page_obj,
            'villes': villes_list,
            'q': q,
            'ville': ville,
            'prix_max': prix_max,
            'date_debut': date_debut,
            'date_fin': date_fin,
            'tri': tri,
            'nb_personnes': nb_personnes,
            'total': total,
        },
    )


def hotel_detail_public(request, pk):
    hotel = get_object_or_404(Hotel, pk=pk)
    date_debut = request.GET.get('date_debut', '')
    date_fin = request.GET.get('date_fin', '')
    nb_personnes = request.GET.get('nb_personnes', '1')
    chambres = hotel.chambres.all()
    dates_valides = False
    duree = 0
    chambres_disponibles = chambres.filter(disponible=True)

    if date_debut and date_fin:
        try:
            d_debut = datetime.strptime(date_debut, '%Y-%m-%d').date()
            d_fin = datetime.strptime(date_fin, '%Y-%m-%d').date()
            if d_fin > d_debut:
                dates_valides = True
                duree = (d_fin - d_debut).days
                chambres_bloquees = Chambre.objects.filter(
                    hotel=hotel,
                    reservations__statut='confirmee',
                    reservations__date_debut__lt=d_fin,
                    reservations__date_fin__gt=d_debut,
                ).values_list('pk', flat=True)
                chambres_disponibles = chambres.exclude(pk__in=chambres_bloquees)
                if nb_personnes.isdigit() and int(nb_personnes) > 1:
                    chambres_disponibles = chambres_disponibles.filter(
                        capacite__gte=int(nb_personnes)
                    )
        except ValueError:
            chambres_disponibles = chambres.filter(disponible=True)

    chambres_affichees = []
    for c in chambres_disponibles:
        total_estime = None
        if dates_valides and duree > 0:
            total_estime = c.prix_nuit * duree
        chambres_affichees.append({'chambre': c, 'total_estime': total_estime})

    return render(
        request,
        'hotel_detail_public.html',
        {
            'hotel': hotel,
            'chambres_affichees': chambres_affichees,
            'chambres_toutes': chambres,
            'date_debut': date_debut,
            'date_fin': date_fin,
            'nb_personnes': nb_personnes,
            'dates_valides': dates_valides,
            'duree': duree,
        },
    )


@login_required(login_url='/connexion/')
def reserver(request, chambre_pk):
    if user_role(request.user) != CustomUser.Role.CLIENT:
        messages.error(request, 'La réservation en ligne est réservée aux clients.')
        return redirect('hotel_list')
    chambre = get_object_or_404(Chambre, pk=chambre_pk)
    hotel = chambre.hotel
    date_debut_init = request.GET.get('date_debut', '')
    date_fin_init = request.GET.get('date_fin', '')
    nb_personnes_init = request.GET.get('nb_personnes', '1')

    def _initial_dates():
        init = {'nombre_personnes': 1}
        if date_debut_init:
            init['date_debut'] = date_debut_init
        if date_fin_init:
            init['date_fin'] = date_fin_init
        if str(nb_personnes_init).isdigit():
            init['nombre_personnes'] = int(nb_personnes_init)
        return init

    if request.method == 'POST':
        form = ClientReservationForm(request.POST)
        if form.is_valid():
            d_debut = form.cleaned_data['date_debut']
            d_fin = form.cleaned_data['date_fin']
            conflit = Reservation.objects.filter(
                chambre=chambre,
                statut__in=['en_attente', 'confirmee'],
                date_debut__lt=d_fin,
                date_fin__gt=d_debut,
            ).exists()
            if conflit:
                form.add_error(
                    None,
                    "Cette chambre n'est pas disponible pour ces dates.",
                )
            elif form.cleaned_data['nombre_personnes'] > chambre.capacite:
                form.add_error(
                    'nombre_personnes',
                    f'Cette chambre accueille au maximum {chambre.capacite} personne(s).',
                )
            else:
                reservation = form.save(commit=False)
                reservation.chambre = chambre
                # Fallbacks defensifs: certains anciens comptes peuvent avoir
                # first_name/last_name vides, on derive alors un nom depuis l'email.
                nom = (request.user.last_name or '').strip()
                prenom = (request.user.first_name or '').strip()
                if not prenom and not nom:
                    email_local = (request.user.email or request.user.username or 'client').split('@')[0]
                    prenom = email_local.replace('.', ' ').replace('_', ' ').strip().title()[:100]
                    nom = 'Client'
                elif not prenom:
                    prenom = 'Client'
                elif not nom:
                    nom = 'Client'

                reservation.client_nom = nom
                reservation.client_prenom = prenom
                reservation.client_email = request.user.email
                reservation.client_telephone = getattr(request.user, 'phone', '') or ''
                reservation.statut = 'en_attente'
                reservation.prix_total_stocke = reservation.calculer_prix_total()
                reservation.save()
                try:
                    send_reservation_confirmation(reservation)
                except Exception as e:
                    logger.error('Email confirmation réservation %s: %s', reservation.pk, e)
                try:
                    send_new_reservation_alert(reservation)
                except Exception as e:
                    logger.error('Email alerte manager réservation %s: %s', reservation.pk, e)
                messages.success(
                    request,
                    'Votre réservation a été créée avec succès ! '
                    'Vous recevrez un email de confirmation. '
                    'Elle est en attente de confirmation par notre équipe.',
                )
                return redirect('client_portal')
    else:
        form = ClientReservationForm(initial=_initial_dates())

    return render(
        request,
        'reserver.html',
        {
            'form': form,
            'chambre': chambre,
            'hotel': hotel,
            'date_debut_init': date_debut_init,
            'date_fin_init': date_fin_init,
        },
    )


# ─── Dashboards (gestion) ─────────────────────────────────────────────────────


def _graph_reservations_series():
    today = date.today()
    date_debut_graph = today - timedelta(days=29)
    # Compatible SQLite/PostgreSQL: groupement direct par champ date.
    reservations_par_jour = (
        Reservation.objects.filter(date_debut__gte=date_debut_graph)
        .values('date_debut')
        .annotate(total=Count('pk'))
        .order_by('date_debut')
    )
    data_dict = {item['date_debut']: item['total'] for item in reservations_par_jour}
    graph_data = []
    for i in range(30):
        jour = date_debut_graph + timedelta(days=i)
        graph_data.append({'date': jour.strftime('%d/%m'), 'total': data_dict.get(jour, 0)})
    return json.dumps([d['date'] for d in graph_data]), json.dumps([d['total'] for d in graph_data])


@admin_required
def dashboard_admin(request):
    today = date.today()
    premier_jour_mois = today.replace(day=1)

    total_hotels = Hotel.objects.count()
    total_chambres = Chambre.objects.count()
    chambres_libres = Chambre.objects.filter(disponible=True).count()

    reservations_aujourd_hui = Reservation.objects.filter(
        date_debut__lte=today,
        date_fin__gte=today,
        statut='confirmee',
    ).count()

    ca_mois = Reservation.objects.filter(
        statut='confirmee',
        date_debut__gte=premier_jour_mois,
        date_debut__lte=today,
    ).aggregate(
        total=Coalesce(
            Sum('prix_total_stocke'),
            Value(Decimal('0')),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        )
    )['total']

    taux_occupation = 0
    if total_chambres > 0:
        taux_occupation = round((total_chambres - chambres_libres) / total_chambres * 100)

    graph_labels, graph_values = _graph_reservations_series()

    dernieres_reservations = (
        Reservation.objects.select_related('chambre__hotel')
        .order_by('-pk')[:5]
    )

    top_hotels = (
        Hotel.objects.annotate(
            nb_reservations=Count(
                'chambres__reservations',
                filter=Q(chambres__reservations__statut='confirmee'),
                distinct=True,
            )
        )
        .order_by('-nb_reservations')[:5]
    )

    managers = CustomUser.objects.filter(role=CustomUser.Role.MANAGER).prefetch_related('hotels_geres')
    managers_hotels = [(m, list(m.hotels_geres.all())) for m in managers]

    max_res = max((h.nb_reservations for h in top_hotels), default=1) or 1

    return render(
        request,
        'dashboard_admin.html',
        {
            'total_hotels': total_hotels,
            'total_chambres': total_chambres,
            'chambres_libres': chambres_libres,
            'reservations_aujourd_hui': reservations_aujourd_hui,
            'ca_mois': ca_mois,
            'taux_occupation': taux_occupation,
            'graph_labels': graph_labels,
            'graph_values': graph_values,
            'dernieres_reservations': dernieres_reservations,
            'top_hotels': top_hotels,
            'managers_hotels': managers_hotels,
            'top_hotels_max_res': max_res,
        },
    )


@manager_required
def dashboard_manager(request):
    today = date.today()
    mes_hotels = Hotel.objects.filter(manager=request.user).annotate(
        nb_chambres_tot=Count('chambres', distinct=True),
        nb_chambres_dispo=Count('chambres', filter=Q(chambres__disponible=True), distinct=True),
        sejours_cours=Count(
            'chambres__reservations',
            filter=Q(
                chambres__reservations__statut='confirmee',
                chambres__reservations__date_debut__lte=today,
                chambres__reservations__date_fin__gte=today,
            ),
            distinct=True,
        ),
    )
    mes_hotel_ids = list(mes_hotels.values_list('pk', flat=True))

    mes_chambres = Chambre.objects.filter(hotel_id__in=mes_hotel_ids) if mes_hotel_ids else Chambre.objects.none()
    total_chambres = mes_chambres.count()
    chambres_libres = mes_chambres.filter(disponible=True).count()
    chambres_occupees = total_chambres - chambres_libres
    taux_occupation = 0
    if total_chambres > 0:
        taux_occupation = round(chambres_occupees / total_chambres * 100)

    mes_reservations = (
        Reservation.objects.filter(chambre__hotel_id__in=mes_hotel_ids)
        .select_related('chambre__hotel')
        if mes_hotel_ids
        else Reservation.objects.none()
    )

    arrivees_aujourd_hui = list(
        mes_reservations.filter(date_debut=today, statut='confirmee').order_by('chambre__numero')
    )
    departs_aujourd_hui = list(
        mes_reservations.filter(date_fin=today, statut='confirmee').order_by('chambre__numero')
    )
    en_attente = list(mes_reservations.filter(statut='en_attente').order_by('date_debut'))

    sejours_en_cours = mes_reservations.filter(
        date_debut__lte=today,
        date_fin__gte=today,
        statut='confirmee',
    ).count()

    dashboard_next = reverse('dashboard_manager')

    return render(
        request,
        'dashboard_manager.html',
        {
            'mes_hotels': mes_hotels,
            'total_chambres': total_chambres,
            'chambres_libres': chambres_libres,
            'chambres_occupees': chambres_occupees,
            'taux_occupation': taux_occupation,
            'arrivees': arrivees_aujourd_hui,
            'departs': departs_aujourd_hui,
            'en_attente': en_attente,
            'sejours_en_cours': sejours_en_cours,
            'today': today,
            'dashboard_next': dashboard_next,
        },
    )


# ─── Hôtels (gestion) ─────────────────────────────────────────────────────────


@admin_or_manager_required
def hotel_list(request):
    queryset = hotels_queryset_for(request.user).annotate(nb_chambres=Count('chambres'))
    q = request.GET.get('q', '')
    ville = request.GET.get('ville', '')
    if q:
        queryset = queryset.filter(
            Q(nom__icontains=q) | Q(ville__icontains=q) | Q(adresse__icontains=q)
        )
    if ville:
        queryset = queryset.filter(ville__icontains=ville)

    paginator = Paginator(queryset, 8)
    hotels = paginator.get_page(request.GET.get('page'))
    villes = Hotel.objects.values_list('ville', flat=True).distinct()
    return render(
        request,
        'reservations/hotel_list.html',
        {'hotels': hotels, 'q': q, 'ville': ville, 'villes': villes},
    )


@admin_or_manager_required
def hotel_detail(request, pk):
    hotel = get_object_or_404(hotels_queryset_for(request.user), pk=pk)
    chambres = hotel.chambres.all()
    reservations = (
        Reservation.objects.filter(chambre__hotel=hotel)
        .select_related('chambre')
        .order_by('-date_creation')[:10]
    )
    return render(
        request,
        'reservations/hotel_detail.html',
        {'hotel': hotel, 'chambres': chambres, 'reservations': reservations},
    )


@admin_required
def hotel_create(request):
    if request.method == 'POST':
        form = HotelForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            hotel = form.save()
            messages.success(request, f"L'hôtel « {hotel.nom} » a été créé avec succès !")
            return redirect('hotel_detail', pk=hotel.pk)
    else:
        form = HotelForm(user=request.user)
    return render(request, 'reservations/hotel_form.html', {'form': form, 'titre': 'Ajouter un hôtel'})


@admin_or_manager_required
def hotel_update(request, pk):
    hotel = get_object_or_404(Hotel, pk=pk)
    if not user_can_manage_hotel(request.user, hotel):
        messages.error(request, "Vous ne pouvez pas modifier cet hôtel.")
        return redirect('hotel_list')
    if request.method == 'POST':
        form = HotelForm(request.POST, request.FILES, instance=hotel, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, f"L'hôtel « {hotel.nom} » a été modifié avec succès !")
            return redirect('hotel_detail', pk=hotel.pk)
    else:
        form = HotelForm(instance=hotel, user=request.user)
    return render(
        request,
        'reservations/hotel_form.html',
        {'form': form, 'titre': 'Modifier un hôtel', 'hotel': hotel},
    )


@admin_required
def hotel_delete(request, pk):
    hotel = get_object_or_404(Hotel, pk=pk)
    if request.method == 'POST':
        nom = hotel.nom
        hotel.delete()
        messages.success(request, f"L'hôtel « {nom} » a été supprimé.")
        return redirect('hotel_list')
    return render(
        request,
        'reservations/confirm_delete.html',
        {'objet': hotel, 'type': 'hôtel', 'retour_url': 'hotel_list'},
    )


# ─── Chambres ─────────────────────────────────────────────────────────────────


def _chambres_queryset_for(user):
    if user.is_superuser or user_role(user) == CustomUser.Role.ADMIN:
        return Chambre.objects.select_related('hotel').all()
    if user_role(user) == CustomUser.Role.MANAGER:
        return Chambre.objects.select_related('hotel').filter(hotel__manager=user)
    return Chambre.objects.none()


@admin_or_manager_required
def chambre_list(request):
    queryset = _chambres_queryset_for(request.user)
    q = request.GET.get('q', '')
    hotel_id = request.GET.get('hotel', '')
    disponible = request.GET.get('disponible', '')

    if q:
        queryset = queryset.filter(Q(numero__icontains=q) | Q(hotel__nom__icontains=q))
    if hotel_id:
        queryset = queryset.filter(hotel_id=hotel_id)
    if disponible == '1':
        queryset = queryset.filter(disponible=True)
    elif disponible == '0':
        queryset = queryset.filter(disponible=False)

    paginator = Paginator(queryset, 10)
    chambres = paginator.get_page(request.GET.get('page'))
    hotels = hotels_queryset_for(request.user)
    return render(
        request,
        'reservations/chambre_list.html',
        {
            'chambres': chambres,
            'q': q,
            'hotels': hotels,
            'hotel_id': hotel_id,
            'disponible': disponible,
        },
    )


@admin_or_manager_required
def chambre_create(request):
    hotel_id = request.GET.get('hotel')
    initial = {}
    if hotel_id and hotels_queryset_for(request.user).filter(pk=hotel_id).exists():
        initial['hotel'] = hotel_id
    if request.method == 'POST':
        form = ChambreForm(request.POST, user=request.user)
        if form.is_valid():
            chambre = form.save()
            messages.success(request, f'La chambre {chambre.numero} a été créée avec succès !')
            return redirect('chambre_list')
    else:
        form = ChambreForm(initial=initial, user=request.user)
    return render(request, 'reservations/chambre_form.html', {'form': form, 'titre': 'Ajouter une chambre'})


@admin_or_manager_required
def chambre_update(request, pk):
    chambre = get_object_or_404(_chambres_queryset_for(request.user), pk=pk)
    if request.method == 'POST':
        form = ChambreForm(request.POST, instance=chambre, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, f'La chambre {chambre.numero} a été modifiée.')
            return redirect('chambre_list')
    else:
        form = ChambreForm(instance=chambre, user=request.user)
    return render(
        request,
        'reservations/chambre_form.html',
        {'form': form, 'titre': 'Modifier une chambre', 'chambre': chambre},
    )


@admin_or_manager_required
def chambre_delete(request, pk):
    chambre = get_object_or_404(_chambres_queryset_for(request.user), pk=pk)
    if request.method == 'POST':
        chambre.delete()
        messages.success(request, 'Chambre supprimée avec succès.')
        return redirect('chambre_list')
    return render(
        request,
        'reservations/confirm_delete.html',
        {'objet': chambre, 'type': 'chambre', 'retour_url': 'chambre_list'},
    )


# ─── Réservations ─────────────────────────────────────────────────────────────


def _reservations_queryset_for(user):
    if user.is_superuser or user_role(user) == CustomUser.Role.ADMIN:
        return Reservation.objects.select_related('chambre__hotel').all()
    if user_role(user) == CustomUser.Role.MANAGER:
        return Reservation.objects.select_related('chambre__hotel').filter(chambre__hotel__manager=user)
    return Reservation.objects.none()


@admin_or_manager_required
def reservation_list(request):
    queryset = _reservations_queryset_for(request.user)
    form = RechercheForm(request.GET)
    q = request.GET.get('q', '')
    statut = request.GET.get('statut', '')
    date_debut = request.GET.get('date_debut', '')
    date_fin = request.GET.get('date_fin', '')

    if q:
        queryset = queryset.filter(
            Q(client_nom__icontains=q)
            | Q(client_prenom__icontains=q)
            | Q(client_email__icontains=q)
            | Q(chambre__hotel__nom__icontains=q)
            | Q(chambre__numero__icontains=q)
        )
    if statut:
        queryset = queryset.filter(statut=statut)
    if date_debut:
        queryset = queryset.filter(date_debut__gte=date_debut)
    if date_fin:
        queryset = queryset.filter(date_fin__lte=date_fin)

    paginator = Paginator(queryset, 10)
    reservations = paginator.get_page(request.GET.get('page'))
    return render(
        request,
        'reservations/reservation_list.html',
        {
            'reservations': reservations,
            'form': form,
            'q': q,
            'statut': statut,
            'statut_choices': Reservation.STATUT_CHOICES,
        },
    )


@admin_or_manager_required
def reservation_detail(request, pk):
    reservation = get_object_or_404(
        _reservations_queryset_for(request.user).select_related('chambre__hotel'),
        pk=pk,
    )
    return render(request, 'reservations/reservation_detail.html', {'reservation': reservation})


@admin_or_manager_required
def reservation_create(request):
    chambre_id = request.GET.get('chambre')
    initial = {}
    if chambre_id and _chambres_queryset_for(request.user).filter(pk=chambre_id).exists():
        initial['chambre'] = chambre_id
    if request.method == 'POST':
        form = ReservationForm(request.POST, user=request.user)
        if form.is_valid():
            reservation = form.save(commit=False)
            reservation.prix_total_stocke = reservation.calculer_prix_total()
            reservation.save()
            try:
                send_reservation_confirmation(reservation)
            except Exception as e:
                logger.error(
                    'Email confirmation échec réservation %s: %s',
                    reservation.pk,
                    e,
                )
            try:
                send_new_reservation_alert(reservation)
            except Exception as e:
                logger.error(
                    'Email alerte manager échec réservation %s: %s',
                    reservation.pk,
                    e,
                )
            messages.success(request, f'Réservation #{reservation.pk} créée avec succès !')
            return redirect('reservation_detail', pk=reservation.pk)
    else:
        form = ReservationForm(initial=initial, user=request.user)
    return render(
        request,
        'reservations/reservation_form.html',
        {'form': form, 'titre': 'Nouvelle réservation'},
    )


@admin_or_manager_required
def reservation_update(request, pk):
    reservation = get_object_or_404(_reservations_queryset_for(request.user), pk=pk)
    hide_dates = True
    if request.method == 'POST':
        ancien_statut = reservation.statut
        form = ReservationForm(request.POST, instance=reservation, user=request.user)
        form.fields.pop('date_debut', None)
        form.fields.pop('date_fin', None)
        if form.is_valid():
            reservation = form.save(commit=False)
            reservation.prix_total_stocke = reservation.calculer_prix_total()
            reservation.save()
            if reservation.statut != ancien_statut:
                if reservation.statut == 'annulee':
                    try:
                        send_cancellation_email(reservation)
                    except Exception as e:
                        logger.error(
                            'Email annulation échec réservation %s: %s',
                            reservation.pk,
                            e,
                        )
                else:
                    try:
                        send_reservation_status_update(reservation, ancien_statut)
                    except Exception as e:
                        logger.error(
                            'Email statut échec réservation %s: %s',
                            reservation.pk,
                            e,
                        )
            messages.success(request, 'Réservation modifiée avec succès !')
            return redirect('reservation_detail', pk=reservation.pk)
    else:
        form = ReservationForm(instance=reservation, user=request.user)
        form.fields.pop('date_debut', None)
        form.fields.pop('date_fin', None)
    return render(
        request,
        'reservations/reservation_form.html',
        {
            'form': form,
            'titre': 'Modifier la réservation',
            'reservation': reservation,
            'hide_dates': hide_dates,
        },
    )


@admin_or_manager_required
def reservation_delete(request, pk):
    reservation = get_object_or_404(_reservations_queryset_for(request.user), pk=pk)
    if request.method == 'POST':
        reservation.delete()
        messages.success(request, 'Réservation supprimée.')
        return redirect('reservation_list')
    return render(
        request,
        'reservations/confirm_delete.html',
        {'objet': reservation, 'type': 'réservation', 'retour_url': 'reservation_list'},
    )


@admin_or_manager_required
def reservation_statut(request, pk):
    reservation = get_object_or_404(_reservations_queryset_for(request.user), pk=pk)
    nouveau_statut = request.POST.get('statut')
    if nouveau_statut in dict(Reservation.STATUT_CHOICES):
        if nouveau_statut == reservation.statut:
            next_url = request.POST.get('next')
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect('reservation_detail', pk=pk)
        ancien_statut = reservation.statut
        reservation.statut = nouveau_statut
        reservation.save()
        if reservation.statut == 'annulee':
            try:
                send_cancellation_email(reservation)
            except Exception as e:
                logger.error(
                    'Email annulation échec réservation %s: %s',
                    reservation.pk,
                    e,
                )
        else:
            try:
                send_reservation_status_update(reservation, ancien_statut)
            except Exception as e:
                logger.error(
                    'Email statut échec réservation %s: %s',
                    reservation.pk,
                    e,
                )
        messages.success(request, f'Statut mis à jour : {reservation.get_statut_display()}')
        next_url = request.POST.get('next')
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
    return redirect('reservation_detail', pk=pk)


# ─── Utilisateurs (admin uniquement) ─────────────────────────────────────────


@admin_required
def utilisateur_list(request):
    utilisateurs = User.objects.all().order_by('username')
    paginator = Paginator(utilisateurs, 10)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'reservations/utilisateur_list.html', {'utilisateurs': page})


@admin_required
def utilisateur_create(request):
    if request.method == 'POST':
        form = UtilisateurForm(request.POST)
        if form.is_valid():
            form.save()
            user = form.instance
            messages.success(request, f'Utilisateur « {user.username} » créé avec succès !')
            return redirect('utilisateur_list')
    else:
        form = UtilisateurForm()
    return render(
        request,
        'reservations/utilisateur_form.html',
        {'form': form, 'titre': 'Ajouter un utilisateur'},
    )


@admin_required
def utilisateur_update(request, pk):
    user = get_object_or_404(User, pk=pk)
    if request.method == 'POST':
        form = UtilisateurEditForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, f'Utilisateur « {user.username} » modifié avec succès !')
            return redirect('utilisateur_list')
    else:
        form = UtilisateurEditForm(instance=user)
    return render(
        request,
        'reservations/utilisateur_form.html',
        {'form': form, 'titre': "Modifier l'utilisateur", 'utilisateur': user},
    )


@admin_required
def utilisateur_delete(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user == request.user:
        messages.error(request, 'Vous ne pouvez pas supprimer votre propre compte.')
        return redirect('utilisateur_list')
    if request.method == 'POST':
        username = user.username
        user.delete()
        messages.success(request, f'Utilisateur « {username} » supprimé.')
        return redirect('utilisateur_list')
    return render(
        request,
        'reservations/confirm_delete.html',
        {'objet': user.username, 'type': 'utilisateur', 'retour_url': 'utilisateur_list'},
    )


@admin_required
def utilisateur_password(request, pk):
    user = get_object_or_404(User, pk=pk)
    if request.method == 'POST':
        form = PasswordChangeForm(user, request.POST)
        if form.is_valid():
            form.save()
            if user == request.user:
                update_session_auth_hash(request, user)
            messages.success(request, f'Mot de passe de « {user.username} » modifié avec succès !')
            return redirect('utilisateur_list')
    else:
        form = PasswordChangeForm(user)
    tw = 'w-full px-3 py-2 border border-slate-200 rounded-lg text-sm outline-none focus:border-[#1E3A5F] transition-all'
    for field in form.fields.values():
        field.widget.attrs['class'] = tw
    return render(
        request,
        'reservations/utilisateur_password.html',
        {'form': form, 'utilisateur': user},
    )

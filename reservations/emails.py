"""
Envoi d'e-mails métier (HTML + texte brut).
Les erreurs sont journalisées ; aucune exception ne doit remonter aux vues.
"""
import logging

from django.conf import settings
from django.core import signing
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.html import strip_tags

from .models import Reservation

logger = logging.getLogger(__name__)

# TODO(Phase D) : lorsque Reservation aura un ForeignKey vers CustomUser (client),
# utiliser reservation.client.email comme destinataire principal et adapter les templates.


def _send_html_email(subject, to_emails, template_name, context):
    """Construit et envoie un e-mail multipart (plain dérivé du HTML)."""
    if not to_emails or not to_emails[0]:
        logger.info('Envoi e-mail ignoré : destinataire vide (%s)', subject)
        return
    html_body = render_to_string(template_name, context)
    plain_body = strip_tags(html_body)
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@localhost')
    msg = EmailMultiAlternatives(subject, plain_body, from_email, to_emails)
    msg.attach_alternative(html_body, 'text/html')
    msg.send(fail_silently=False)


def send_verification_email(user, request):
    """Lien de vérification e-mail (24 h). Nécessite l'URL nommée verify_email."""
    try:
        token = signing.dumps({'user_id': user.pk}, salt='email-verify')
        verify_url = settings.FRONTEND_URL.rstrip('/') + reverse('verify_email', args=[token])
        context = {
            'user': user,
            'verify_url': verify_url,
            'expiration_heures': 24,
        }
        subject = 'Vérifiez votre adresse email — HotelManager'
        if not user.email:
            logger.info('send_verification_email : utilisateur %s sans email', user.pk)
            return
        _send_html_email(subject, [user.email], 'emails/verification.html', context)
    except Exception as e:
        logger.error('send_verification_email échec user %s: %s', getattr(user, 'pk', '?'), e)


def send_reservation_confirmation(reservation):
    """Confirmation au client (champs texte client_email)."""
    try:
        reservation = Reservation.objects.select_related('chambre__hotel', 'chambre').get(pk=reservation.pk)
        to = reservation.client_email
        if not to:
            logger.info(
                'send_reservation_confirmation : pas d’email client pour réservation %s',
                reservation.pk,
            )
            return
        detail_url = settings.FRONTEND_URL.rstrip('/') + reverse(
            'reservation_detail', args=[reservation.pk]
        )
        duree = (reservation.date_fin - reservation.date_debut).days
        context = {
            'reservation': reservation,
            'hotel': reservation.chambre.hotel,
            'chambre': reservation.chambre,
            'prix_total': reservation.get_prix_total(),
            'duree': duree,
            'detail_url': detail_url,
        }
        subject = f'Confirmation de votre réservation #{reservation.pk} — HotelManager'
        _send_html_email(subject, [to], 'emails/reservation_confirmation.html', context)
    except Exception as e:
        logger.error('send_reservation_confirmation échec réservation %s: %s', reservation.pk, e)


def send_reservation_status_update(reservation, ancien_statut):
    """Notification de changement de statut."""
    try:
        reservation = Reservation.objects.select_related('chambre__hotel', 'chambre').get(pk=reservation.pk)
        to = reservation.client_email
        if not to:
            logger.info(
                'send_reservation_status_update : pas d’email client pour réservation %s',
                reservation.pk,
            )
            return
        detail_url = settings.FRONTEND_URL.rstrip('/') + reverse(
            'reservation_detail', args=[reservation.pk]
        )
        context = {
            'reservation': reservation,
            'ancien_statut': ancien_statut,
            'nouveau_statut': reservation.statut,
            'ancien_statut_display': dict(Reservation.STATUT_CHOICES).get(ancien_statut, ancien_statut),
            'nouveau_statut_display': reservation.get_statut_display(),
            'hotel': reservation.chambre.hotel,
            'detail_url': detail_url,
        }
        subject = f'Mise à jour de votre réservation #{reservation.pk} — HotelManager'
        _send_html_email(subject, [to], 'emails/reservation_status.html', context)
    except Exception as e:
        logger.error('send_reservation_status_update échec réservation %s: %s', reservation.pk, e)


def send_cancellation_email(reservation):
    """Annulation confirmée au client."""
    try:
        reservation = Reservation.objects.select_related('chambre__hotel', 'chambre').get(pk=reservation.pk)
        to = reservation.client_email
        if not to:
            logger.info(
                'send_cancellation_email : pas d’email client pour réservation %s',
                reservation.pk,
            )
            return
        hotels_url = settings.FRONTEND_URL.rstrip('/') + '/hotels/'
        context = {
            'reservation': reservation,
            'hotel': reservation.chambre.hotel,
            'chambre': reservation.chambre,
            'prix_total': reservation.get_prix_total(),
            'hotels_url': hotels_url,
        }
        subject = f'Annulation de votre réservation #{reservation.pk} — HotelManager'
        _send_html_email(subject, [to], 'emails/cancellation.html', context)
    except Exception as e:
        logger.error('send_cancellation_email échec réservation %s: %s', reservation.pk, e)


def send_new_reservation_alert(reservation):
    """Alerte manager de l’hôtel (si assigné)."""
    try:
        reservation = Reservation.objects.select_related('chambre__hotel', 'chambre').get(pk=reservation.pk)
        hotel = reservation.chambre.hotel
        manager = hotel.manager
        if manager is None:
            logger.info(
                'send_new_reservation_alert : pas de manager assigné pour l’hôtel « %s » (réservation %s)',
                hotel.nom,
                reservation.pk,
            )
            return
        to = manager.email
        if not to:
            logger.info(
                'send_new_reservation_alert : manager %s sans email (réservation %s)',
                manager.pk,
                reservation.pk,
            )
            return
        dashboard_url = settings.FRONTEND_URL.rstrip('/') + reverse(
            'reservation_detail', args=[reservation.pk]
        )
        context = {
            'reservation': reservation,
            'hotel': hotel,
            'chambre': reservation.chambre,
            'manager': manager,
            'dashboard_url': dashboard_url,
        }
        subject = f'Nouvelle réservation #{reservation.pk} — {hotel.nom}'
        _send_html_email(subject, [to], 'emails/new_reservation_alert.html', context)
    except Exception as e:
        logger.error('send_new_reservation_alert échec réservation %s: %s', reservation.pk, e)


def send_password_reset_email(user, reset_url):
    """Réinitialisation mot de passe (lien fourni par l’appelant)."""
    try:
        context = {
            'user': user,
            'reset_url': reset_url,
            'expiration_heures': 1,
        }
        subject = 'Réinitialisation de votre mot de passe — HotelManager'
        if not user.email:
            logger.info('send_password_reset_email : utilisateur %s sans email', user.pk)
            return
        _send_html_email(subject, [user.email], 'emails/password_reset.html', context)
    except Exception as e:
        logger.error('send_password_reset_email échec user %s: %s', getattr(user, 'pk', '?'), e)


def send_reminder_email(reservation):
    """Rappel J-1 (commande management ou tâche planifiée)."""
    try:
        reservation = Reservation.objects.select_related('chambre__hotel', 'chambre').get(pk=reservation.pk)
        to = reservation.client_email
        if not to:
            logger.info('send_reminder_email : pas d’email client pour réservation %s', reservation.pk)
            return
        context = {
            'reservation': reservation,
            'hotel': reservation.chambre.hotel,
            'chambre': reservation.chambre,
            'date_debut': reservation.date_debut,
        }
        subject = f'Rappel : votre séjour commence demain — {reservation.chambre.hotel.nom}'
        _send_html_email(subject, [to], 'emails/reminder.html', context)
    except Exception as e:
        logger.error('send_reminder_email échec réservation %s: %s', reservation.pk, e)

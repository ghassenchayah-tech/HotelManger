from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Reservation


@receiver(post_save, sender=Reservation)
def sync_chambre_disponibilite(sender, instance, **kwargs):
    """
    Met à jour Chambre.disponible selon les réservations confirmées sur la chambre.
    Utilise save(update_fields=['disponible']) pour limiter les effets de bord.
    """
    chambre = instance.chambre

    if instance.statut == 'confirmee':
        if chambre.disponible:
            chambre.disponible = False
            chambre.save(update_fields=['disponible'])
    elif instance.statut in ('annulee', 'terminee'):
        autres_confirmees = (
            Reservation.objects.filter(chambre=chambre, statut='confirmee')
            .exclude(pk=instance.pk)
            .exists()
        )
        if not autres_confirmees and not chambre.disponible:
            chambre.disponible = True
            chambre.save(update_fields=['disponible'])
    else:
        # ex. en_attente : libérer la chambre si plus aucune réservation confirmée
        if not Reservation.objects.filter(chambre=chambre, statut='confirmee').exists():
            if not chambre.disponible:
                chambre.disponible = True
                chambre.save(update_fields=['disponible'])


@receiver(post_delete, sender=Reservation)
def liberer_chambre_apres_suppression(sender, instance, **kwargs):
    """Si la réservation supprimée était confirmée, réévalue la disponibilité."""
    if instance.statut == 'confirmee':
        chambre = instance.chambre
        autres_confirmees = Reservation.objects.filter(chambre=chambre, statut='confirmee').exists()
        if not autres_confirmees and not chambre.disponible:
            chambre.disponible = True
            chambre.save(update_fields=['disponible'])

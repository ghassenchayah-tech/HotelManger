"""
Contrôle d'accès par rôle (Phase 1).
Admin : accès total. Manager : hôtels assignés uniquement. Client : hors back-office ici.
"""
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect

from .models import CustomUser, Hotel


def user_role(user):
    if not user.is_authenticated:
        return None
    return getattr(user, 'role', CustomUser.Role.CLIENT)


def is_staff_role(user):
    """Admin ou manager (ou superuser Django)."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return user_role(user) in (CustomUser.Role.ADMIN, CustomUser.Role.MANAGER)


def is_admin(user):
    if not user.is_authenticated:
        return False
    return user.is_superuser or user_role(user) == CustomUser.Role.ADMIN


def hotels_queryset_for(user):
    """Queryset des hôtels visibles par l'utilisateur."""
    qs = Hotel.objects.all()
    if is_admin(user):
        return qs
    if user_role(user) == CustomUser.Role.MANAGER:
        return qs.filter(manager=user)
    return qs.none()


def user_can_manage_hotel(user, hotel):
    if not user.is_authenticated:
        return False
    if is_admin(user):
        return True
    if user_role(user) == CustomUser.Role.MANAGER:
        return hotel.manager_id == user.id
    return False


def admin_required(view_func):
    """Accès réservé aux administrateurs (role=admin ou is_superuser)."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f'{settings.LOGIN_URL}?next={request.get_full_path()}')
        if not is_admin(request.user):
            messages.error(request, 'Accès réservé aux administrateurs.')
            return redirect('client_portal' if user_role(request.user) == CustomUser.Role.CLIENT else 'hotel_list')
        return view_func(request, *args, **kwargs)

    return _wrapped


def manager_required(view_func):
    """Accès réservé aux managers (seuls les managers, pas les admins sauf si on combine)."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f'{settings.LOGIN_URL}?next={request.get_full_path()}')
        if user_role(request.user) != CustomUser.Role.MANAGER and not request.user.is_superuser:
            messages.error(request, 'Accès réservé aux managers.')
            return redirect('hotel_list' if is_staff_role(request.user) else 'client_portal')
        return view_func(request, *args, **kwargs)

    return _wrapped


def admin_or_manager_required(view_func):
    """Back-office hôtel / chambres / réservations : admin ou manager assigné."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f'{settings.LOGIN_URL}?next={request.get_full_path()}')
        if user_role(request.user) == CustomUser.Role.CLIENT:
            messages.warning(request, "Cette section n'est pas accessible aux clients.")
            return redirect('client_portal')
        if not is_staff_role(request.user):
            return redirect(settings.LOGIN_URL)
        return view_func(request, *args, **kwargs)

    return _wrapped


class RoleRequiredMixin(LoginRequiredMixin):
    """
    Mixin pour les vues basées sur les classes.
    Sous-classes définissent allowed_roles : tuple de valeurs CustomUser.Role.
    """

    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        role = user_role(request.user)
        if role == CustomUser.Role.CLIENT:
            messages.warning(request, "Cette section n'est pas accessible aux clients.")
            return redirect('client_portal')
        if request.user.is_superuser or role in self.allowed_roles:
            return super().dispatch(request, *args, **kwargs)
        messages.error(request, "Vous n'avez pas l'autorisation d'accéder à cette page.")
        return redirect('hotel_list')


class AdminRequiredMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if is_admin(request.user):
            return super().dispatch(request, *args, **kwargs)
        messages.error(request, 'Accès réservé aux administrateurs.')
        return redirect('client_portal' if user_role(request.user) == CustomUser.Role.CLIENT else 'hotel_list')


class AdminOrManagerRequiredMixin(RoleRequiredMixin):
    allowed_roles = (CustomUser.Role.ADMIN, CustomUser.Role.MANAGER)

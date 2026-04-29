from django.contrib.auth import views as auth_views
from django.urls import path
from . import views
from .forms import TailwindPasswordResetForm, TailwindSetPasswordForm

urlpatterns = [
    path('', views.home, name='home'),
    path('hotels/', views.hotel_list_public, name='hotel_list_public'),
    path('hotels/<int:pk>/', views.hotel_detail_public, name='hotel_detail_public'),
    path('reserver/<int:chambre_pk>/', views.reserver, name='reserver'),
    path('mon-compte/', views.client_portal, name='client_portal'),
    path(
        'mon-compte/annuler/<int:pk>/',
        views.annuler_reservation_client,
        name='annuler_reservation_client',
    ),
    path('mon-compte/profil/', views.update_profile, name='update_profile'),
    path('mon-compte/mot-de-passe/', views.change_password_client, name='change_password_client'),
    path('gestion/dashboard/', views.dashboard_admin, name='dashboard_admin'),
    path('gestion/dashboard/manager/', views.dashboard_manager, name='dashboard_manager'),
    path('gestion/hotels/', views.hotel_list, name='hotel_list'),
    path('gestion/hotels/ajouter/', views.hotel_create, name='hotel_create'),
    path('gestion/hotels/<int:pk>/', views.hotel_detail, name='hotel_detail'),
    path('gestion/hotels/<int:pk>/modifier/', views.hotel_update, name='hotel_update'),
    path('gestion/hotels/<int:pk>/supprimer/', views.hotel_delete, name='hotel_delete'),
    path(
        'mot-de-passe-oublie/',
        auth_views.PasswordResetView.as_view(
            template_name='password_reset_form.html',
            form_class=TailwindPasswordResetForm,
            email_template_name='emails/password_reset_plain.txt',
            html_email_template_name='emails/password_reset_django.html',
            subject_template_name='emails/password_reset_subject.txt',
            success_url='/mot-de-passe-oublie/envoye/',
        ),
        name='password_reset',
    ),
    path(
        'mot-de-passe-oublie/envoye/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'reinitialiser/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='password_reset_confirm.html',
            form_class=TailwindSetPasswordForm,
            success_url='/reinitialiser/succes/',
        ),
        name='password_reset_confirm',
    ),
    path(
        'reinitialiser/succes/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
    path('inscription/', views.register, name='register'),
    path('verifier-email/<str:token>/', views.verify_email, name='verify_email'),
    path('renvoyer-verification/', views.resend_verification, name='resend_verification'),
    path('email-envoye/', views.email_sent, name='email_sent'),
    path('login/', views.login_view, name='login'),
    path('connexion/', views.login_view, name='connexion'),
    path('logout/', views.logout_view, name='logout'),
    path('deconnexion/', views.logout_view, name='deconnexion'),
    path('chambres/', views.chambre_list, name='chambre_list'),
    path('chambres/ajouter/', views.chambre_create, name='chambre_create'),
    path('chambres/<int:pk>/modifier/', views.chambre_update, name='chambre_update'),
    path('chambres/<int:pk>/supprimer/', views.chambre_delete, name='chambre_delete'),
    path('reservations/', views.reservation_list, name='reservation_list'),
    path('reservations/ajouter/', views.reservation_create, name='reservation_create'),
    path('reservations/<int:pk>/', views.reservation_detail, name='reservation_detail'),
    path('reservations/<int:pk>/modifier/', views.reservation_update, name='reservation_update'),
    path('reservations/<int:pk>/supprimer/', views.reservation_delete, name='reservation_delete'),
    path('reservations/<int:pk>/statut/', views.reservation_statut, name='reservation_statut'),
    path('utilisateurs/', views.utilisateur_list, name='utilisateur_list'),
    path('utilisateurs/ajouter/', views.utilisateur_create, name='utilisateur_create'),
    path('utilisateurs/<int:pk>/modifier/', views.utilisateur_update, name='utilisateur_update'),
    path('utilisateurs/<int:pk>/supprimer/', views.utilisateur_delete, name='utilisateur_delete'),
    path('utilisateurs/<int:pk>/password/', views.utilisateur_password, name='utilisateur_password'),
]

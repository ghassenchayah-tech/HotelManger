import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm, UserCreationForm
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from .models import CustomUser, Hotel, Chambre, Reservation
from .permissions import hotels_queryset_for

User = get_user_model()

TW_INPUT = 'w-full px-3 py-2 border border-slate-200 rounded-lg text-sm outline-none focus:border-[#1E3A5F] transition-all'
TW_SELECT = 'w-full px-3 py-2 border border-slate-200 rounded-lg text-sm outline-none focus:border-[#1E3A5F] bg-white transition-all'
TW_TEXTAREA = 'w-full px-3 py-2 border border-slate-200 rounded-lg text-sm outline-none focus:border-[#1E3A5F] transition-all resize-none'
TW_CHECKBOX = 'w-4 h-4 accent-[#1E3A5F] cursor-pointer'
TW_INPUT_ROUNDED_L = 'flex-1 px-3 py-2 border border-slate-200 rounded-l-lg text-sm outline-none focus:border-[#1E3A5F] transition-all'


class HotelForm(forms.ModelForm):
    class Meta:
        model = Hotel
        fields = [
            'nom',
            'ville',
            'adresse',
            'description',
            'telephone',
            'email',
            'etoiles',
            'image',
            'manager',
        ]
        widgets = {
            'nom': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': "Nom de l'hôtel"}),
            'ville': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Ville'}),
            'adresse': forms.Textarea(attrs={'class': TW_TEXTAREA, 'rows': 3, 'placeholder': 'Adresse complète'}),
            'description': forms.Textarea(
                attrs={'class': TW_TEXTAREA, 'rows': 4, 'placeholder': "Description de l'hôtel"}
            ),
            'telephone': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': '+216 XX XXX XXX'}),
            'email': forms.EmailInput(attrs={'class': TW_INPUT, 'placeholder': 'contact@hotel.com'}),
            'etoiles': forms.Select(attrs={'class': TW_SELECT}),
            'image': forms.FileInput(
                attrs={
                    'class': 'w-full text-sm text-slate-500 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:text-xs file:font-semibold file:bg-navy/10 file:text-[#1E3A5F] hover:file:bg-navy/20 border border-slate-200 rounded-lg p-1.5'
                }
            ),
            'manager': forms.Select(attrs={'class': TW_SELECT}),
        }

    def __init__(self, *args, user=None, **kwargs):
        self._current_user = user
        super().__init__(*args, **kwargs)
        if user:
            role = getattr(user, 'role', None)
            if role == CustomUser.Role.MANAGER or (not user.is_superuser and role != CustomUser.Role.ADMIN):
                self.fields.pop('manager', None)
            else:
                self.fields['manager'].queryset = User.objects.filter(role=CustomUser.Role.MANAGER).order_by(
                    'username'
                )
                self.fields['manager'].required = False

    def clean_nom(self):
        nom = self.cleaned_data.get('nom')
        if nom and len(nom) < 3:
            raise ValidationError("Le nom de l'hôtel doit contenir au moins 3 caractères.")
        return nom


class ChambreForm(forms.ModelForm):
    class Meta:
        model = Chambre
        fields = ['hotel', 'numero', 'type_chambre', 'prix_nuit', 'capacite', 'disponible', 'description']
        widgets = {
            'hotel': forms.Select(attrs={'class': TW_SELECT}),
            'numero': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Ex: 101, A2...'}),
            'type_chambre': forms.Select(attrs={'class': TW_SELECT}),
            'prix_nuit': forms.NumberInput(
                attrs={'class': TW_INPUT_ROUNDED_L, 'min': '0', 'step': '0.01', 'placeholder': '0.00'}
            ),
            'capacite': forms.NumberInput(attrs={'class': TW_INPUT, 'min': '1', 'max': '10'}),
            'disponible': forms.CheckboxInput(attrs={'class': TW_CHECKBOX}),
            'description': forms.Textarea(attrs={'class': TW_TEXTAREA, 'rows': 3}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user:
            self.fields['hotel'].queryset = hotels_queryset_for(user).order_by('nom')

    def clean_prix_nuit(self):
        prix = self.cleaned_data.get('prix_nuit')
        if prix is not None and prix <= 0:
            raise ValidationError('Le prix doit être supérieur à 0.')
        return prix


class ReservationForm(forms.ModelForm):
    class Meta:
        model = Reservation
        fields = [
            'chambre',
            'client_nom',
            'client_prenom',
            'client_email',
            'client_telephone',
            'date_debut',
            'date_fin',
            'statut',
            'notes',
        ]
        widgets = {
            'chambre': forms.Select(attrs={'class': TW_SELECT}),
            'client_nom': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Nom'}),
            'client_prenom': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Prénom'}),
            'client_email': forms.EmailInput(attrs={'class': TW_INPUT, 'placeholder': 'email@exemple.com'}),
            'client_telephone': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': '+216 XX XXX XXX'}),
            'date_debut': forms.DateInput(attrs={'class': TW_INPUT, 'type': 'date'}),
            'date_fin': forms.DateInput(attrs={'class': TW_INPUT, 'type': 'date'}),
            'statut': forms.Select(attrs={'class': TW_SELECT}),
            'notes': forms.Textarea(attrs={'class': TW_TEXTAREA, 'rows': 3, 'placeholder': 'Demandes spéciales...'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        hotels = hotels_queryset_for(user) if user else Hotel.objects.all()
        q = Q(disponible=True, hotel__in=hotels)
        if self.instance.pk and self.instance.chambre_id:
            q = q | Q(pk=self.instance.chambre_id)
        self.fields['chambre'].queryset = Chambre.objects.filter(q).select_related('hotel').distinct()

    def clean(self):
        cleaned_data = super().clean()
        date_debut = cleaned_data.get('date_debut')
        date_fin = cleaned_data.get('date_fin')
        chambre = cleaned_data.get('chambre')

        if date_debut and date_fin:
            if date_debut < timezone.now().date():
                raise ValidationError("La date d'arrivée ne peut pas être dans le passé.")
            if date_fin <= date_debut:
                raise ValidationError('La date de départ doit être après la date d\'arrivée.')

            if chambre:
                conflits = Reservation.objects.filter(
                    chambre=chambre,
                    statut__in=['en_attente', 'confirmee'],
                    date_debut__lt=date_fin,
                    date_fin__gt=date_debut,
                )
                if self.instance.pk:
                    conflits = conflits.exclude(pk=self.instance.pk)
                if conflits.exists():
                    raise ValidationError('Cette chambre est déjà réservée pour ces dates.')

        return cleaned_data


class RechercheForm(forms.Form):
    q = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Rechercher par nom, ville, client...'}),
    )
    ville = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Ville'}),
    )
    date_debut = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'class': TW_INPUT, 'type': 'date'}),
    )
    date_fin = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'class': TW_INPUT, 'type': 'date'}),
    )


class UtilisateurForm(UserCreationForm):
    first_name = forms.CharField(
        max_length=150,
        required=False,
        label='Prénom',
        widget=forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Prénom'}),
    )
    last_name = forms.CharField(
        max_length=150,
        required=False,
        label='Nom',
        widget=forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Nom de famille'}),
    )
    email = forms.EmailField(
        required=False,
        label='Email',
        widget=forms.EmailInput(attrs={'class': TW_INPUT, 'placeholder': 'email@exemple.com'}),
    )
    role = forms.ChoiceField(
        choices=CustomUser.Role.choices,
        initial=CustomUser.Role.MANAGER,
        label='Rôle',
        widget=forms.Select(attrs={'class': TW_SELECT}),
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        label='Téléphone',
        widget=forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': '+216 XX XXX XXX'}),
    )

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email', 'role', 'phone', 'password1', 'password2']
        widgets = {
            'username': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': "Nom d'utilisateur"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['password1'].widget.attrs['class'] = TW_INPUT
        self.fields['password2'].widget.attrs['class'] = TW_INPUT
        self.fields['password1'].label = 'Mot de passe'
        self.fields['password2'].label = 'Confirmer le mot de passe'

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = self.cleaned_data.get('role', CustomUser.Role.MANAGER)
        user.phone = self.cleaned_data.get('phone', '')
        if commit:
            user.save()
        return user


class UtilisateurEditForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email', 'role', 'phone', 'is_active', 'email_verified']
        widgets = {
            'username': forms.TextInput(attrs={'class': TW_INPUT}),
            'first_name': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Prénom'}),
            'last_name': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Nom'}),
            'email': forms.EmailInput(attrs={'class': TW_INPUT, 'placeholder': 'email@exemple.com'}),
            'role': forms.Select(attrs={'class': TW_SELECT}),
            'phone': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Téléphone'}),
            'is_active': forms.CheckboxInput(attrs={'class': TW_CHECKBOX}),
            'email_verified': forms.CheckboxInput(attrs={'class': TW_CHECKBOX}),
        }
        labels = {
            'username': "Nom d'utilisateur",
            'first_name': 'Prénom',
            'last_name': 'Nom',
            'email': 'Email',
            'role': 'Rôle',
            'phone': 'Téléphone',
            'is_active': 'Compte actif',
            'email_verified': 'Email vérifié',
        }


class ClientRegisterForm(forms.ModelForm):
    password1 = forms.CharField(
        label='Mot de passe',
        widget=forms.PasswordInput(attrs={'placeholder': 'Minimum 8 caractères'}),
    )
    password2 = forms.CharField(
        label='Confirmer le mot de passe',
        widget=forms.PasswordInput(attrs={'placeholder': 'Répétez le mot de passe'}),
    )

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email', 'phone']
        widgets = {
            'first_name': forms.TextInput(attrs={'placeholder': 'Prénom'}),
            'last_name': forms.TextInput(attrs={'placeholder': 'Nom'}),
            'email': forms.EmailInput(attrs={'placeholder': 'vous@email.com'}),
            'phone': forms.TextInput(attrs={'placeholder': 'Téléphone (optionnel)'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['first_name'].required = True
        self.fields['last_name'].required = True
        self.fields['first_name'].widget.attrs['class'] = TW_INPUT
        self.fields['last_name'].widget.attrs['class'] = TW_INPUT
        self.fields['email'].widget.attrs['class'] = TW_INPUT
        self.fields['phone'].required = False
        self.fields['phone'].widget.attrs['class'] = TW_INPUT
        self.fields['password1'].widget.attrs['class'] = TW_INPUT
        self.fields['password2'].widget.attrs['class'] = TW_INPUT

    def clean_email(self):
        value = self.cleaned_data.get('email')
        if value and User.objects.filter(email__iexact=value).exists():
            raise forms.ValidationError('Cette adresse email est déjà utilisée.')
        return value

    def clean_password1(self):
        value = self.cleaned_data.get('password1')
        if value is None:
            return value
        if len(value) < 8:
            raise forms.ValidationError('Le mot de passe doit contenir au moins 8 caractères.')
        if re.search(r'[A-Z]', value) is None:
            raise forms.ValidationError('Le mot de passe doit contenir au moins une majuscule.')
        if re.search(r'\d', value) is None:
            raise forms.ValidationError('Le mot de passe doit contenir au moins un chiffre.')
        return value

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password1')
        p2 = cleaned.get('password2')
        if p1 and p2 and p1 != p2:
            self.add_error('password2', 'Les mots de passe ne correspondent pas.')
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data['email']
        user.role = CustomUser.Role.CLIENT
        user.is_active = False
        user.email_verified = False
        user.set_password(self.cleaned_data['password1'])
        if commit:
            user.save()
        return user


class ResendVerificationForm(forms.Form):
    email = forms.EmailField(
        label='Adresse email',
        widget=forms.EmailInput(attrs={'placeholder': 'votre@email.com'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].widget.attrs['class'] = TW_INPUT


class ClientProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'phone', 'avatar']
        widgets = {
            'first_name': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Prénom'}),
            'last_name': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Nom'}),
            'phone': forms.TextInput(attrs={'class': TW_INPUT, 'placeholder': 'Téléphone'}),
            'avatar': forms.ClearableFileInput(
                attrs={
                    'class': 'w-full text-sm text-slate-500 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:text-xs file:font-semibold file:bg-navy/10 file:text-[#1E3A5F] hover:file:bg-navy/20 border border-slate-200 rounded-lg p-1.5'
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['first_name'].required = True
        self.fields['last_name'].required = True
        self.fields['phone'].required = False
        self.fields['avatar'].required = False


class TailwindPasswordResetForm(PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].widget.attrs['class'] = TW_INPUT
        self.fields['email'].widget.attrs['placeholder'] = 'vous@email.com'


class TailwindSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['new_password1'].widget.attrs['class'] = TW_INPUT
        self.fields['new_password1'].widget.attrs['placeholder'] = 'Nouveau mot de passe'
        self.fields['new_password2'].widget.attrs['class'] = TW_INPUT
        self.fields['new_password2'].widget.attrs['placeholder'] = 'Confirmer le mot de passe'


class ClientReservationForm(forms.ModelForm):
    class Meta:
        model = Reservation
        fields = ['date_debut', 'date_fin', 'nombre_personnes', 'notes']
        widgets = {
            'date_debut': forms.DateInput(attrs={'type': 'date'}),
            'date_fin': forms.DateInput(attrs={'type': 'date'}),
            'nombre_personnes': forms.NumberInput(attrs={'min': 1, 'max': 20}),
            'notes': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Demandes spéciales...'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        tw = 'w-full px-3 py-2 border border-gray-200 rounded-lg text-sm outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500'
        self.fields['date_debut'].widget.attrs['class'] = tw
        self.fields['date_fin'].widget.attrs['class'] = tw
        self.fields['nombre_personnes'].widget.attrs['class'] = tw
        self.fields['notes'].widget.attrs['class'] = (
            'w-full px-3 py-2 border border-gray-200 rounded-lg text-sm outline-none '
            'focus:ring-2 focus:ring-blue-500 resize-none'
        )

    def clean(self):
        cleaned = super().clean()
        from datetime import date

        d_debut = cleaned.get('date_debut')
        d_fin = cleaned.get('date_fin')
        if d_debut and d_fin:
            if d_debut < date.today():
                self.add_error('date_debut', "La date d'arrivée ne peut pas être dans le passé.")
            if d_fin <= d_debut:
                self.add_error('date_fin', "La date de départ doit être après la date d'arrivée.")
        return cleaned


class ClientPasswordChangeForm(forms.Form):
    ancien_mdp = forms.CharField(
        label='Mot de passe actuel',
        widget=forms.PasswordInput(attrs={'class': TW_INPUT, 'placeholder': 'Mot de passe actuel'}),
    )
    nouveau_mdp = forms.CharField(
        label='Nouveau mot de passe',
        widget=forms.PasswordInput(attrs={'class': TW_INPUT, 'placeholder': 'Nouveau mot de passe'}),
    )
    confirmation = forms.CharField(
        label='Confirmer',
        widget=forms.PasswordInput(attrs={'class': TW_INPUT, 'placeholder': 'Confirmer le mot de passe'}),
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        pw = 'w-full px-3 py-2 border border-gray-200 rounded-lg text-sm outline-none focus:ring-2 focus:ring-blue-500'
        self.fields['ancien_mdp'].widget.attrs['class'] = pw
        self.fields['nouveau_mdp'].widget.attrs['class'] = pw
        self.fields['confirmation'].widget.attrs['class'] = pw

    def clean_ancien_mdp(self):
        value = self.cleaned_data.get('ancien_mdp')
        if value and not self.user.check_password(value):
            raise forms.ValidationError('Le mot de passe actuel est incorrect.')
        return value

    def clean_nouveau_mdp(self):
        value = self.cleaned_data.get('nouveau_mdp')
        if value is None:
            return value
        if len(value) < 8:
            raise forms.ValidationError('Le mot de passe doit contenir au moins 8 caractères.')
        if re.search(r'[A-Z]', value) is None:
            raise forms.ValidationError('Le mot de passe doit contenir au moins une majuscule.')
        if re.search(r'\d', value) is None:
            raise forms.ValidationError('Le mot de passe doit contenir au moins un chiffre.')
        return value

    def clean(self):
        cleaned = super().clean()
        n1 = cleaned.get('nouveau_mdp')
        n2 = cleaned.get('confirmation')
        if n1 and n2 and n1 != n2:
            self.add_error('confirmation', 'Les mots de passe ne correspondent pas.')
        return cleaned

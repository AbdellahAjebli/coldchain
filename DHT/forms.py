from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User

from .models import Operateur


class ConnexionForm(AuthenticationForm):
    """Formulaire de connexion avec un message clair si le compte est désactivé."""

    def clean(self):
        try:
            return super().clean()
        except forms.ValidationError:
            # Django refuse les comptes désactivés comme un mauvais mot de passe.
            # On vérifie si c'est le cas pour afficher un message compréhensible.
            username = self.cleaned_data.get("username")
            password = self.cleaned_data.get("password")
            user = User.objects.filter(username=username).first()
            if user and not user.is_active and user.check_password(password):
                raise forms.ValidationError(
                    "Votre compte est désactivé. Contactez l'administrateur.",
                    code="inactive",
                )
            raise


class CompteForm(forms.Form):
    """Création ou modification d'un compte opérateur par l'administrateur."""

    username = forms.CharField(label="Nom d'utilisateur", max_length=150)
    first_name = forms.CharField(label="Prénom", max_length=150, required=False)
    last_name = forms.CharField(label="Nom", max_length=150, required=False)
    password = forms.CharField(label="Mot de passe", widget=forms.PasswordInput, required=False)
    role = forms.ChoiceField(label="Rôle", choices=Operateur.Role.choices)
    telephone = forms.CharField(label="Téléphone", max_length=25)
    is_active = forms.BooleanField(label="Compte actif", required=False, initial=True)

    def __init__(self, *args, user=None, **kwargs):
        # user = None : création ; sinon : modification de ce compte
        self.user = user
        super().__init__(*args, **kwargs)
        if user is None:
            self.fields["password"].required = True
        else:
            self.fields["password"].help_text = "Laisser vide pour garder le mot de passe actuel."

    def clean_username(self):
        username = self.cleaned_data["username"]
        autres = User.objects.filter(username=username)
        if self.user:
            autres = autres.exclude(pk=self.user.pk)
        if autres.exists():
            raise forms.ValidationError("Ce nom d'utilisateur existe déjà.")
        return username

    def clean_role(self):
        # Le modèle impose un seul opérateur par rôle (role unique=True) :
        # on affiche une erreur claire au lieu d'une erreur de base de données.
        role = self.cleaned_data["role"]
        autres = Operateur.objects.filter(role=role)
        if self.user:
            autres = autres.exclude(user=self.user)
        deja = autres.first()
        if deja:
            raise forms.ValidationError(f"Le rôle {role} est déjà attribué à {deja.user.username}.")
        return role

    def clean(self):
        donnees = super().clean()
        password = donnees.get("password")
        if password:
            # Mêmes règles de mot de passe que le reste de Django (8 caractères minimum, etc.)
            utilisateur = self.user or User(username=donnees.get("username", ""))
            try:
                password_validation.validate_password(password, utilisateur)
            except forms.ValidationError as e:
                self.add_error("password", e)
        return donnees

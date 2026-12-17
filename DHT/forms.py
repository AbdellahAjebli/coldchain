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
                    "Votre compte est désactivé. Contactez le CEO.",
                    code="inactive",
                )
            raise


# Rôles que le CEO peut attribuer : il n'y a qu'un seul CEO, créé avec "creer_ceo"
ROLES_ATTRIBUABLES = [
    (Operateur.Role.TECH, Operateur.Role.TECH.label),
    (Operateur.Role.MANAGER, Operateur.Role.MANAGER.label),
]


class CompteForm(forms.Form):
    """Création ou modification d'un compte TECH ou MANAGER par le CEO."""

    username = forms.CharField(label="Nom d'utilisateur", max_length=150)
    first_name = forms.CharField(label="Prénom", max_length=150, required=False)
    last_name = forms.CharField(label="Nom", max_length=150, required=False)
    password = forms.CharField(label="Mot de passe", widget=forms.PasswordInput, required=False)
    role = forms.ChoiceField(label="Rôle", choices=ROLES_ATTRIBUABLES)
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

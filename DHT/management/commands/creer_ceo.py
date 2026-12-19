"""Crée le CEO, ou donne le rôle CEO à un compte qui existe déjà.

Lancement :  python manage.py creer_ceo
- Nouveau nom d'utilisateur : le compte est créé, le mot de passe est demandé au clavier.
- Nom déjà existant (ex. compte créé avec createsuperuser) : la commande demande
  confirmation puis lui donne le rôle CEO. Son mot de passe ne change pas.

Il ne peut y avoir qu'un seul CEO. Les droits du CEO viennent de son rôle,
pas du statut superutilisateur.
"""
from getpass import getpass

from django.contrib.auth import password_validation
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from DHT.models import Operateur


class Command(BaseCommand):
    help = "Crée le compte CEO ou donne le rôle CEO à un compte existant"

    def add_arguments(self, parser):
        parser.add_argument("--username", help="Nom d'utilisateur du CEO")
        parser.add_argument("--telephone", help="Téléphone du CEO")
        parser.add_argument("--oui", action="store_true",
                            help="Ne pas demander de confirmation pour un compte existant")

    def handle(self, *args, **options):
        ceo = Operateur.objects.filter(role=Operateur.Role.CEO).first()
        if ceo:
            raise CommandError(
                f"Un CEO existe déjà : {ceo.user.username}. Il ne peut y en avoir qu'un. "
                f"Connectez-vous avec ce compte."
            )

        username = options["username"] or input("Nom d'utilisateur du CEO : ").strip()
        telephone = options["telephone"] or input("Téléphone : ").strip()
        if not username or not telephone:
            raise CommandError("Le nom d'utilisateur et le téléphone sont obligatoires.")

        user = User.objects.filter(username=username).first()
        if user:
            self.promouvoir(user, telephone, options["oui"])
        else:
            self.creer(username, telephone)

    def promouvoir(self, user, telephone, oui):
        """Donne le rôle CEO à un compte existant (mot de passe inchangé)."""
        profil = Operateur.objects.filter(user=user).first()
        ancien = f"rôle actuel : {profil.role}" if profil else "aucun rôle actuellement"
        if not oui:
            reponse = input(f"Le compte {user.username} existe déjà ({ancien}). "
                            f"Lui donner le rôle CEO ? (o/n) : ")
            if reponse.strip().lower() not in ("o", "oui", "y", "yes"):
                raise CommandError("Annulé, aucun changement.")

        with transaction.atomic():
            if profil is None:
                profil = Operateur(user=user)
            profil.role = Operateur.Role.CEO
            profil.telephone = telephone
            profil.save()
            if not user.is_active:
                user.is_active = True
                user.save(update_fields=["is_active"])
        self.stdout.write(self.style.SUCCESS(
            f"{user.username} est maintenant CEO (mot de passe inchangé). "
            f"Reconnectez-vous : le menu Comptes apparaît."
        ))

    def creer(self, username, telephone):
        """Crée un nouveau compte CEO (pas superutilisateur)."""
        password = getpass("Mot de passe : ")
        if password != getpass("Mot de passe (confirmation) : "):
            raise CommandError("Les deux mots de passe sont différents.")
        try:
            password_validation.validate_password(password, User(username=username))
        except ValidationError as e:
            raise CommandError(" ".join(e.messages))

        with transaction.atomic():
            user = User.objects.create_user(username=username, password=password)
            Operateur.objects.create(user=user, role=Operateur.Role.CEO, telephone=telephone)
        self.stdout.write(self.style.SUCCESS(f"Compte CEO {username} créé."))

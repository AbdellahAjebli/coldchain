"""Crée le premier (et unique) compte CEO.

Lancement :  python manage.py creer_ceo
Le mot de passe est demandé au clavier (jamais écrit dans le code).
Le compte CEO est un compte ordinaire (pas superutilisateur) : ses droits
dans l'application viennent de son rôle CEO.
"""
from getpass import getpass

from django.contrib.auth import password_validation
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from DHT.models import Operateur


class Command(BaseCommand):
    help = "Crée le compte CEO (administrateur fonctionnel de l'application)"

    def add_arguments(self, parser):
        parser.add_argument("--username", help="Nom d'utilisateur du CEO")
        parser.add_argument("--telephone", help="Téléphone du CEO")

    def handle(self, *args, **options):
        ceo = Operateur.objects.filter(role=Operateur.Role.CEO).first()
        if ceo:
            raise CommandError(f"Un CEO existe déjà : {ceo.user.username}. Il ne peut y en avoir qu'un.")

        username = options["username"] or input("Nom d'utilisateur du CEO : ").strip()
        telephone = options["telephone"] or input("Téléphone : ").strip()
        if not username or not telephone:
            raise CommandError("Le nom d'utilisateur et le téléphone sont obligatoires.")
        if User.objects.filter(username=username).exists():
            raise CommandError(f"Le nom d'utilisateur {username} existe déjà.")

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

from django.conf import settings
from django.db import models


class Dht11(models.Model):
    # null=True : le capteur peut envoyer une mesure vide (test "null" de la partie C)
    temperature = models.FloatField(null=True, blank=True)
    humidity = models.FloatField(null=True, blank=True)
    date = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.temperature} °C / {self.humidity} %"


class Incident(models.Model):
    debut = models.DateTimeField()
    fin = models.DateTimeField(null=True, blank=True)
    en_cours = models.BooleanField(default=True)
    temperature_min = models.FloatField()
    temperature_max = models.FloatField()
    ack1 = models.BooleanField(default=False)
    ack2 = models.BooleanField(default=False)
    ack3 = models.BooleanField(default=False)
    message1 = models.TextField(blank=True)
    message2 = models.TextField(blank=True)
    message3 = models.TextField(blank=True)
    duree = models.DurationField(null=True, blank=True)

    def cloturer(self, instant):
        if self.en_cours:
            self.fin = instant
            self.duree = instant - self.debut
            self.en_cours = False
            self.save()

    def __str__(self):
        etat = "en cours" if self.en_cours else "clôturé"
        return f"Incident {self.id} ({etat})"


class Operateur(models.Model):
    class Role(models.TextChoices):
        TECH = "TECH", "Technical Fridge Manager"
        MANAGER = "MANAGER", "Fridge Manager"
        CEO = "CEO", "CEO"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    # Plusieurs TECH et MANAGER sont autorisés (plus de unique=True sur le rôle)
    role = models.CharField(max_length=10, choices=Role.choices)
    telephone = models.CharField(max_length=25)
    token_telegram = models.CharField(max_length=200, blank=True)
    chat_id_telegram = models.CharField(max_length=50, blank=True)

    class Meta:
        constraints = [
            # Un seul CEO : index unique sur "role" limité aux lignes où role = CEO.
            # La base de données refuse donc un deuxième CEO, même hors de l'interface.
            models.UniqueConstraint(
                fields=["role"], condition=models.Q(role="CEO"), name="un_seul_ceo"
            ),
        ]

    def __str__(self):
        return self.user.username

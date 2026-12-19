"""Reçoit les mesures du DHT11 par MQTT (ancien projet IOT_MQTT).

Lancement (dans un terminal séparé du serveur) :  python manage.py mqtt_subscriber
Message attendu sur sensors/<id>/dht11 : {"temperature": 5.2, "humidity": 60}

Ce script ne fait que RECEVOIR les mesures : il ne commande aucune LED.
Il n'est pas démarré par runserver : on le lance une seule fois, à la main.
(Deux subscribers avec le même client_id se déconnecteraient l'un l'autre.)
"""
import json

import paho.mqtt.client as mqtt
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from DHT.models import Dht11
from DHT.services import traiter_mesure


def on_connect(client, userdata, flags, rc, properties=None):
    if rc != 0:
        print("Connexion MQTT refusée :", rc)
        return
    client.subscribe(settings.MQTT_TOPIC_DHT, qos=1)
    print("MQTT connecté, abonné à", settings.MQTT_TOPIC_DHT)
    print("Laissez ce terminal ouvert : chaque mesure reçue s'affiche ici.")


def on_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload.decode())
        with transaction.atomic():
            mesure = Dht11.objects.create(
                temperature=data.get("temperature"),
                humidity=data.get("humidity"),
            )
            traiter_mesure(mesure)  # même détection d'incident que l'API
        print("Mesure enregistrée :", mesure)
    except Exception as e:
        print("Message ignoré :", e)


class Command(BaseCommand):
    help = "Abonné MQTT : enregistre les mesures DHT11 et détecte les incidents"

    def handle(self, *args, **options):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="django-coldchain")
        client.on_connect = on_connect
        client.on_message = on_message
        try:
            client.connect(settings.MQTT_HOST, settings.MQTT_PORT, 60)
        except OSError as e:
            raise CommandError(
                f"Broker MQTT introuvable sur {settings.MQTT_HOST}:{settings.MQTT_PORT} ({e}). "
                f"Lancez Mosquitto puis relancez cette commande."
            )
        client.loop_forever()

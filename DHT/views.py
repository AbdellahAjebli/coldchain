from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Dht11, Incident, Operateur

# Numéro d'ACK de chaque rôle (ack1/message1 pour TECH, etc.)
NUM_ACK = {"TECH": 1, "MANAGER": 2, "CEO": 3}


def compteurs():
    """Mission 4 : nombre d'incidents ouverts et clôturés."""
    return {
        "nb_ouverts": Incident.objects.filter(en_cours=True).count(),
        "nb_clotures": Incident.objects.filter(en_cours=False).count(),
    }


@login_required
def dashboard(request):
    profil = Operateur.objects.filter(user=request.user).first()
    mesures = list(Dht11.objects.order_by("-date")[:20])
    # Dernière valeur non vide de chaque capteur (une mesure peut être null)
    derniere_temp = Dht11.objects.exclude(temperature=None).order_by("-date").first()
    derniere_hum = Dht11.objects.exclude(humidity=None).order_by("-date").first()
    incident = Incident.objects.filter(en_cours=True).first()

    # Données du graphe (de la plus ancienne à la plus récente)
    graphe = [
        {"date": timezone.localtime(m.date).strftime("%H:%M"), "temp": m.temperature}
        for m in reversed(mesures)
    ]

    # Commentaires de l'incident en cours (un par rôle)
    commentaires = []
    if incident:
        for role, n in NUM_ACK.items():
            message = getattr(incident, f"message{n}")
            if message:
                commentaires.append({"role": role, "message": message})

    contexte = {
        "profil": profil,
        "mesures": mesures,
        "derniere_temp": derniere_temp,
        "derniere_hum": derniere_hum,
        "incident": incident,
        "commentaires": commentaires,
        "graphe": graphe,
    }
    contexte.update(compteurs())
    return render(request, "dashboard.html", contexte)


@login_required
def latest_json(request):
    m = Dht11.objects.order_by("-date").first()
    if m is None:
        return JsonResponse({"erreur": "Aucune mesure"}, status=404)
    return JsonResponse({
        "temperature": m.temperature,
        "humidity": m.humidity,
        "date": timezone.localtime(m.date).strftime("%Y-%m-%d %H:%M:%S"),
    })


def page_graphe(request, champ, titre, unite):
    """Vue commune aux deux graphes (température et humidité)."""
    mesures = Dht11.objects.order_by("-date")[:50]
    points = [
        {"date": timezone.localtime(m.date).strftime("%d/%m %H:%M"), "valeur": getattr(m, champ)}
        for m in reversed(mesures)
    ]
    return render(request, "graph.html", {"titre": titre, "unite": unite, "points": points})


@login_required
def graph_temp(request):
    return page_graphe(request, "temperature", "Température", "°C")


@login_required
def graph_hum(request):
    return page_graphe(request, "humidity", "Humidité", "%")


@login_required
def incidents(request):
    profil = Operateur.objects.filter(user=request.user).first()
    if profil is None:
        return HttpResponseForbidden("Profil requis")

    liste = Incident.objects.order_by("-debut")
    # Mission 2 : savoir si le rôle connecté a déjà acquitté chaque incident
    n = NUM_ACK[profil.role]
    for i in liste:
        i.deja_acquitte = getattr(i, f"ack{n}")

    contexte = {"incidents": liste, "profil": profil}
    contexte.update(compteurs())
    return render(request, "incidents.html", contexte)


@login_required
@require_POST
def acquitter(request, pk):
    profil = Operateur.objects.filter(user=request.user).first()
    if profil is None:
        return HttpResponseForbidden("Profil requis")

    i = get_object_or_404(Incident, pk=pk)
    n = NUM_ACK[profil.role]  # le rôle vient du serveur, pas du navigateur
    ack = f"ack{n}"
    msg = f"message{n}"

    # Mission 2 : refuser une seconde modification côté serveur
    if getattr(i, ack):
        return HttpResponseForbidden("Incident déjà acquitté par votre rôle")

    setattr(i, ack, True)
    setattr(i, msg, request.POST.get("message", ""))
    i.save(update_fields=[ack, msg])
    return redirect("incidents")


# ---- Partie MQTT (ancien projet IOT_MQTT) : commande de la LED ----
@login_required
@require_POST
def led(request, etat):
    etat = etat.upper()
    if etat not in ["ON", "OFF"]:
        return JsonResponse({"erreur": "etat doit être ON ou OFF"}, status=400)
    try:
        import paho.mqtt.publish as publish
        publish.single(settings.MQTT_TOPIC_LED, payload=etat,
                       hostname=settings.MQTT_HOST, port=settings.MQTT_PORT)
    except Exception as e:  # broker absent, paho non installé...
        return JsonResponse({"erreur": f"MQTT indisponible : {e}"}, status=503)
    return JsonResponse({"led": etat})

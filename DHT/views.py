import csv
from datetime import datetime, time, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import CompteForm
from .models import Dht11, Incident, Operateur

# Numéro d'ACK de chaque rôle (ack1/message1 pour TECH, etc.)
NUM_ACK = {"TECH": 1, "MANAGER": 2, "CEO": 3}


def page_refusee(request, message):
    """Page d'erreur 403 lisible (au lieu d'un simple texte)."""
    return render(request, "refuse.html", {"message": message}, status=403)


def message_sans_profil(request):
    return page_refusee(
        request,
        "Votre compte n'a pas de profil Operateur (rôle TECH, MANAGER ou CEO). "
        "Demandez au CEO de vous attribuer un rôle.",
    )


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


# ---- Surveillance : filtre des mesures (graphes + export CSV) ----
# Périodes rapides proposées au-dessus du graphe
PERIODES = {
    "1h": ("Dernière heure", timedelta(hours=1)),
    "24h": ("24 heures", timedelta(hours=24)),
    "7j": ("7 jours", timedelta(days=7)),
    "30j": ("30 jours", timedelta(days=30)),
}
NB_PAR_DEFAUT = 50  # sans filtre : les 50 dernières mesures (comportement d'origine)


def lire_date(texte):
    """Convertit 'AAAA-MM-JJ' (champ <input type=date>) en date, ou None."""
    try:
        return datetime.strptime(texte, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def filtrer_mesures(request):
    """Lit le filtre dans l'URL (?periode=24h ou ?debut=...&fin=...).

    Renvoie (mesures triées de la plus ancienne à la plus récente, filtre, erreur).
    Le même filtre sert au graphe et au fichier CSV téléchargé.
    """
    periode = request.GET.get("periode", "")
    texte_debut = request.GET.get("debut", "")
    texte_fin = request.GET.get("fin", "")
    filtre = {"periode": periode, "debut": texte_debut, "fin": texte_fin, "description": ""}
    erreur = None
    mesures = Dht11.objects.all()

    if periode in PERIODES:
        libelle, duree = PERIODES[periode]
        mesures = mesures.filter(date__gte=timezone.now() - duree)
        filtre["description"] = libelle
    elif texte_debut or texte_fin:
        debut, fin = lire_date(texte_debut), lire_date(texte_fin)
        if (texte_debut and debut is None) or (texte_fin and fin is None):
            erreur = "Date invalide (format attendu : AAAA-MM-JJ)."
        elif debut and fin and fin < debut:
            erreur = "La date de fin doit être après la date de début."
        else:
            tz = timezone.get_current_timezone()
            if debut:
                mesures = mesures.filter(date__gte=timezone.make_aware(datetime.combine(debut, time.min), tz))
            if fin:
                # La date de fin est incluse : on va jusqu'à minuit le lendemain
                lendemain = datetime.combine(fin + timedelta(days=1), time.min)
                mesures = mesures.filter(date__lt=timezone.make_aware(lendemain, tz))
            du = debut.strftime("%d/%m/%Y") if debut else "le début"
            au = fin.strftime("%d/%m/%Y") if fin else "aujourd'hui"
            filtre["description"] = f"Du {du} au {au}"
    elif periode == "tout":
        filtre["description"] = "Toutes les mesures"

    if erreur:
        return [], filtre, erreur
    if not filtre["description"]:
        # Aucun filtre : les dernières mesures, comme avant
        filtre["description"] = f"{NB_PAR_DEFAUT} dernières mesures"
        return list(reversed(mesures.order_by("-date")[:NB_PAR_DEFAUT])), filtre, None
    return list(mesures.order_by("date")), filtre, None


def page_graphe(request, champ, titre, unite, nom_url):
    """Vue commune aux deux graphes (température et humidité), avec filtre."""
    mesures, filtre, erreur = filtrer_mesures(request)
    points = [
        {"date": timezone.localtime(m.date).strftime("%d/%m %H:%M"), "valeur": getattr(m, champ)}
        for m in mesures
    ]
    valeurs = [p["valeur"] for p in points if p["valeur"] is not None]
    contexte = {
        "titre": titre,
        "unite": unite,
        "points": points,
        "filtre": filtre,
        "erreur": erreur,
        "periodes": [(code, libelle) for code, (libelle, _) in PERIODES.items()],
        "nom_url": nom_url,
        # Le lien CSV reprend exactement le filtre affiché
        "requete": request.GET.urlencode(),
        "nb": len(valeurs),
        "mini": min(valeurs) if valeurs else None,
        "maxi": max(valeurs) if valeurs else None,
        "moyenne": round(sum(valeurs) / len(valeurs), 1) if valeurs else None,
    }
    return render(request, "graph.html", contexte)


@login_required
def graph_temp(request):
    return page_graphe(request, "temperature", "Température", "°C", "graph_temp")


@login_required
def graph_hum(request):
    return page_graphe(request, "humidity", "Humidité", "%", "graph_hum")


def reponse_csv(nom_fichier):
    """Réponse CSV lisible par Excel en français (séparateur ; et BOM UTF-8)."""
    reponse = HttpResponse(content_type="text/csv; charset=utf-8")
    reponse["Content-Disposition"] = f'attachment; filename="{nom_fichier}"'
    reponse.write("\ufeff")
    return reponse, csv.writer(reponse, delimiter=";")


@login_required
def export_mesures_csv(request):
    """Télécharge les mesures en CSV, avec le même filtre que le graphe."""
    mesures, _, erreur = filtrer_mesures(request)
    if erreur:
        return HttpResponse(erreur, status=400, content_type="text/plain; charset=utf-8")
    reponse, ecrire = reponse_csv(f"mesures_{timezone.localdate():%Y-%m-%d}.csv")
    ecrire.writerow(["id", "date", "temperature_c", "humidite_pct"])
    for m in mesures:
        ecrire.writerow([
            m.id,
            timezone.localtime(m.date).strftime("%Y-%m-%d %H:%M:%S"),
            "" if m.temperature is None else m.temperature,
            "" if m.humidity is None else m.humidity,
        ])
    return reponse


@login_required
def incidents(request):
    profil = Operateur.objects.filter(user=request.user).first()
    if profil is None:
        return message_sans_profil(request)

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
        return message_sans_profil(request)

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


def texte_csv(texte):
    """Évite qu'Excel interprète un message commençant par = + - @ comme une formule."""
    return "'" + texte if texte[:1] in ("=", "+", "-", "@") else texte


@login_required
def export_incidents_csv(request):
    """Gestion d'incidents : historique complet en CSV (réservé aux opérateurs)."""
    if not Operateur.objects.filter(user=request.user).exists():
        return message_sans_profil(request)

    def heure(d):
        return timezone.localtime(d).strftime("%Y-%m-%d %H:%M:%S") if d else ""

    reponse, ecrire = reponse_csv(f"incidents_{timezone.localdate():%Y-%m-%d}.csv")
    ecrire.writerow([
        "id", "etat", "debut", "fin", "duree", "temperature_min", "temperature_max",
        "ack_tech", "message_tech", "ack_manager", "message_manager", "ack_ceo", "message_ceo",
    ])
    for i in Incident.objects.order_by("-debut"):
        ecrire.writerow([
            i.id, "en cours" if i.en_cours else "clôturé", heure(i.debut), heure(i.fin),
            i.duree or "", i.temperature_min, i.temperature_max,
            "oui" if i.ack1 else "non", texte_csv(i.message1),
            "oui" if i.ack2 else "non", texte_csv(i.message2),
            "oui" if i.ack3 else "non", texte_csv(i.message3),
        ])
    return reponse


# ---- Mesures de l'ESP en temps réel (lues par le JavaScript du dashboard) ----
@login_required
def live_json(request):
    """Dernières valeurs + état de la connexion de l'ESP, appelé toutes les 3 s."""
    derniere = Dht11.objects.order_by("-date").first()
    derniere_temp = Dht11.objects.exclude(temperature=None).order_by("-date").first()
    derniere_hum = Dht11.objects.exclude(humidity=None).order_by("-date").first()
    mesures = Dht11.objects.order_by("-date")[:20]
    incident = Incident.objects.filter(en_cours=True).first()

    if derniere is None:
        etat = "aucune"      # aucune mesure reçue
        age = None
    else:
        age = int((timezone.now() - derniere.date).total_seconds())
        # "connecte" si la dernière mesure est récente, sinon "ancienne"
        etat = "connecte" if age <= settings.ESP_DELAI_HORS_LIGNE else "ancienne"

    def heure(m):
        return timezone.localtime(m.date).strftime("%d/%m %H:%M:%S") if m else None

    def age_de(m):
        """Âge en secondes d'une mesure (None si aucune)."""
        return int((timezone.now() - m.date).total_seconds()) if m else None

    return JsonResponse({
        "etat": etat,
        "age_secondes": age,
        "derniere_reception": heure(derniere),
        "temperature": derniere_temp.temperature if derniere_temp else None,
        "humidity": derniere_hum.humidity if derniere_hum else None,
        # Âge de la dernière température et de la dernière humidité (cartes du dashboard)
        "age_temp": age_de(derniere_temp),
        "age_hum": age_de(derniere_hum),
        "heure_temp": heure(derniere_temp),
        "heure_hum": heure(derniere_hum),
        "incident_id": incident.id if incident else None,
        # Liste pour le tableau et le graphe (de la plus récente à la plus ancienne)
        "mesures": [
            {"id": m.id, "date": heure(m), "temperature": m.temperature, "humidity": m.humidity}
            for m in mesures
        ],
    })


# ---- Gestion des comptes (réservée au CEO) ----
def est_ceo(user):
    """Le CEO est l'administrateur fonctionnel : on se base sur son rôle, pas sur is_staff."""
    return Operateur.objects.filter(user=user, role=Operateur.Role.CEO).exists()


def ceo_requis(vue):
    """Décorateur : connexion obligatoire + profil Operateur avec le rôle CEO."""
    @login_required
    def verif(request, *args, **kwargs):
        if not est_ceo(request.user):
            message = "Seul le CEO peut gérer les comptes."
            if request.user.is_superuser:
                message += (" Un superutilisateur n'est pas CEO : lancez "
                            "« python manage.py creer_ceo » avec votre nom d'utilisateur "
                            "pour lui donner le rôle CEO.")
            return page_refusee(request, message)
        return vue(request, *args, **kwargs)
    return verif


def compte_gerable(user):
    """Le CEO gère les comptes TECH, MANAGER ou sans profil, jamais le CEO ni un superutilisateur."""
    return not user.is_superuser and not est_ceo(user)


@ceo_requis
def comptes(request):
    # Les superutilisateurs techniques (createsuperuser) ne font pas partie de l'interface métier
    utilisateurs = User.objects.filter(is_superuser=False).order_by("username")
    for u in utilisateurs:
        u.profil = Operateur.objects.filter(user=u).first()
        u.gerable = compte_gerable(u)
    return render(request, "comptes.html", {"utilisateurs": utilisateurs})


def enregistrer_compte(form, user):
    """Crée ou met à jour le User et son profil Operateur (dans une transaction)."""
    d = form.cleaned_data
    with transaction.atomic():
        if user is None:
            user = User(is_staff=False, is_superuser=False)  # compte ordinaire
        user.username = d["username"]
        user.first_name = d["first_name"]
        user.last_name = d["last_name"]
        user.is_active = d["is_active"]
        if d["password"]:
            user.set_password(d["password"])
        user.save()

        profil, _ = Operateur.objects.get_or_create(
            user=user, defaults={"role": d["role"], "telephone": d["telephone"]}
        )
        profil.role = d["role"]  # TECH ou MANAGER uniquement (voir CompteForm)
        profil.telephone = d["telephone"]
        profil.save()
    return user


@ceo_requis
def creer_compte(request):
    form = CompteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = enregistrer_compte(form, None)
        messages.success(request, f"Compte {user.username} créé.")
        return redirect("comptes")
    return render(request, "compte_form.html", {"form": form, "titre": "Nouveau compte"})


@ceo_requis
def modifier_compte(request, pk):
    user = get_object_or_404(User, pk=pk)
    if not compte_gerable(user):
        return page_refusee(request, "Le compte CEO ne se modifie pas depuis cette page.")

    profil = Operateur.objects.filter(user=user).first()
    initial = {
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "is_active": user.is_active,
        "role": profil.role if profil else None,
        "telephone": profil.telephone if profil else "",
    }
    form = CompteForm(request.POST or None, initial=initial, user=user)
    if request.method == "POST" and form.is_valid():
        enregistrer_compte(form, user)
        messages.success(request, f"Compte {user.username} mis à jour.")
        return redirect("comptes")
    return render(request, "compte_form.html", {"form": form, "titre": f"Modifier {user.username}"})


@ceo_requis
@require_POST
def activer_compte(request, pk):
    """Bouton Activer / Désactiver de la liste des comptes."""
    user = get_object_or_404(User, pk=pk)
    if not compte_gerable(user):
        return page_refusee(request, "Le compte CEO ne peut pas être désactivé.")
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    etat = "activé" if user.is_active else "désactivé"
    messages.success(request, f"Compte {user.username} {etat}.")
    return redirect("comptes")

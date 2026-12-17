"""Bonus : appel téléphonique automatique quand un incident est créé.

Service utilisé : CallMeBot (gratuit). Il passe un appel vocal Telegram
et lit le message à voix haute. Il suffit d'une simple requête HTTP GET :
    http://api.callmebot.com/start.php?user=@pseudo&text=...&lang=fr-FR-Standard-A

Si CALLMEBOT_USER est vide, aucun appel n'est passé.
Une erreur réseau n'empêche jamais l'API d'enregistrer la mesure.
"""
import logging
import threading
from urllib.parse import urlencode
from urllib.request import urlopen

from django.conf import settings

logger = logging.getLogger(__name__)


def construire_url(incident):
    """Construit l'URL CallMeBot avec le message à lire."""
    texte = (
        f"Alerte chaîne du froid. Incident numéro {incident.id}. "
        f"Température mesurée : {incident.temperature_max:g} degrés. "
        "La plage normale est de 2 à 8 degrés."
    )
    params = {
        "user": settings.CALLMEBOT_USER,
        "text": texte,
        "lang": settings.CALLMEBOT_LANG,
        "rpt": 2,  # le message est répété 2 fois
    }
    return f"{settings.CALLMEBOT_URL}?{urlencode(params)}"


def appeler(incident):
    """Passe l'appel (bloquant). Renvoie True si la requête a abouti."""
    if not settings.CALLMEBOT_USER:
        return False  # pas configuré : on ne fait rien
    try:
        with urlopen(construire_url(incident), timeout=settings.CALLMEBOT_TIMEOUT) as reponse:
            logger.info("Appel CallMeBot lancé (HTTP %s)", reponse.status)
        return True
    except Exception as erreur:  # réseau coupé, service en panne, etc.
        logger.warning("Appel CallMeBot impossible : %s", erreur)
        return False


def lancer_appel(incident):
    """Lance l'appel en arrière-plan pour ne pas ralentir l'API."""
    if not settings.CALLMEBOT_USER:
        return
    threading.Thread(target=appeler, args=(incident,), daemon=True).start()

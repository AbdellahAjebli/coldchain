"""Bonus : alerte téléphonique automatique quand un incident est créé.

Service utilisé : CallMeBot (gratuit, usage personnel).
1. On essaie d'abord un APPEL vocal Telegram (une voix lit le message) :
       http://api.callmebot.com/start.php?user=@pseudo&text=...&lang=fr-FR-Standard-A
2. Si l'appel échoue (ex. erreur FLOOD = trop d'appels en ce moment, ou réseau),
   on envoie en secours un MESSAGE WhatsApp :
       https://api.callmebot.com/whatsapp.php?phone=+212...&text=...&apikey=...
   (CallMeBot ne propose pas d'appel WhatsApp gratuit, seulement des messages.)

Si rien n'est configuré dans .env, aucune alerte n'est envoyée.
Une erreur réseau n'empêche jamais l'API d'enregistrer la mesure.
"""
import logging
import threading
from urllib.parse import urlencode
from urllib.request import urlopen

from django.conf import settings

logger = logging.getLogger(__name__)


def texte_alerte(incident):
    return (
        f"Alerte chaîne du froid. Incident numéro {incident.id}. "
        f"Température mesurée : {incident.temperature_max:g} degrés. "
        "La plage normale est de 2 à 8 degrés."
    )


def requete(url):
    """Envoie la requête GET et renvoie le texte de la réponse."""
    with urlopen(url, timeout=settings.CALLMEBOT_TIMEOUT) as reponse:
        return reponse.read().decode("utf-8", errors="replace")


def appeler(incident):
    """Appel vocal Telegram. Renvoie True seulement si l'appel est vraiment parti."""
    if not settings.CALLMEBOT_USER:
        return False
    params = {
        "user": settings.CALLMEBOT_USER,
        "text": texte_alerte(incident),
        "lang": settings.CALLMEBOT_LANG,
        "rpt": 2,  # le message est répété 2 fois
    }
    try:
        page = requete(f"{settings.CALLMEBOT_URL}?{urlencode(params)}")
    except Exception as erreur:  # réseau coupé, service en panne, etc.
        logger.warning("Appel Telegram impossible : %s", erreur)
        return False
    # CallMeBot répond toujours HTTP 200 : l'échec est écrit dans la page (ex. "Error: FLOOD")
    if "Error" in page:
        logger.warning("Appel Telegram refusé par CallMeBot : %s", page.strip()[-200:])
        return False
    logger.info("Appel Telegram lancé")
    return True


def message_whatsapp(incident):
    """Message WhatsApp de secours. Renvoie True si la requête a abouti."""
    if not (settings.CALLMEBOT_WHATSAPP_PHONE and settings.CALLMEBOT_WHATSAPP_APIKEY):
        return False
    params = {
        "phone": settings.CALLMEBOT_WHATSAPP_PHONE,
        "text": "⚠️ " + texte_alerte(incident),
        "apikey": settings.CALLMEBOT_WHATSAPP_APIKEY,
    }
    try:
        requete(f"{settings.CALLMEBOT_WHATSAPP_URL}?{urlencode(params)}")
        logger.info("Message WhatsApp envoyé")
        return True
    except Exception as erreur:
        logger.warning("Message WhatsApp impossible : %s", erreur)
        return False


def alerter(incident):
    """Appel Telegram d'abord, puis WhatsApp si l'appel n'a pas marché."""
    if not appeler(incident):
        message_whatsapp(incident)


def lancer_appel(incident):
    """Lance l'alerte en arrière-plan pour ne pas ralentir l'API."""
    threading.Thread(target=alerter, args=(incident,), daemon=True).start()

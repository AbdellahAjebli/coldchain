"""Bonus : alerte téléphonique automatique quand un incident est créé.

0. Notification ntfy (https://ntfy.sh, appli gratuite, sans compte) en priorité MAX :
   le téléphone vibre longtemps et sonne, même écran verrouillé.
       POST https://ntfy.sh/<sujet>   (le corps = le message)
Ensuite, avec CallMeBot (gratuit, usage personnel) :
1. On essaie d'abord un APPEL vocal Telegram (une voix lit le message) :
       http://api.callmebot.com/start.php?user=@pseudo&text=...&lang=fr-FR-Standard-A
2. En plus, chaque opérateur qui a renseigné son token et son chat_id Telegram
   (modèle Operateur, dans l'admin) reçoit un MESSAGE de son bot Telegram.
   C'est l'API officielle de Telegram : gratuite, sans limite et très fiable.
3. Si l'appel échoue (ex. erreur FLOOD = trop d'appels en ce moment, ou réseau),
   on envoie en secours un MESSAGE WhatsApp :
       https://api.callmebot.com/whatsapp.php?phone=+212...&text=...&apikey=...
   (CallMeBot ne propose pas d'appel WhatsApp gratuit, seulement des messages.)

Si rien n'est configuré dans .env, aucune alerte n'est envoyée.
Une erreur réseau n'empêche jamais l'API d'enregistrer la mesure.
"""
import logging
import threading
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings

from .models import Operateur

logger = logging.getLogger(__name__)


def texte_alerte(incident):
    return (
        f"Alerte chaîne du froid. Incident numéro {incident.id}. "
        f"Température mesurée : {incident.temperature_max:g} degrés. "
        "La plage normale est de 2 à 8 degrés."
    )


def requete(url):
    """Envoie la requête (GET, ou POST pour ntfy) et renvoie le texte de la réponse."""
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


def notification_ntfy(incident):
    """Notification ntfy en priorité maximale. Renvoie True si elle est partie."""
    if not settings.NTFY_TOPIC:
        return False
    req = Request(
        f"{settings.NTFY_URL}/{settings.NTFY_TOPIC}",
        data=texte_alerte(incident).encode("utf-8"),
        headers={
            "Title": "Alerte chaine du froid",   # sans accent : en-tête HTTP
            "Priority": "urgent",                # = 5 : longue vibration + son
            "Tags": "rotating_light,thermometer",
        },
        method="POST",
    )
    try:
        requete(req)
        logger.info("Notification ntfy envoyée sur %s/%s", settings.NTFY_URL, settings.NTFY_TOPIC)
        return True
    except Exception as erreur:
        logger.warning("Notification ntfy impossible : %s", erreur)
        return False


def messages_bot_telegram(incident):
    """Message du bot Telegram de chaque opérateur configuré. Renvoie le nombre envoyé."""
    envoyes = 0
    operateurs = Operateur.objects.exclude(token_telegram="").exclude(chat_id_telegram="")
    for op in operateurs:
        params = {"chat_id": op.chat_id_telegram, "text": "🚨 " + texte_alerte(incident)}
        url = f"{settings.TELEGRAM_API_URL}/bot{op.token_telegram}/sendMessage?{urlencode(params)}"
        try:
            requete(url)
            envoyes += 1
        except Exception as erreur:  # on n'écrit pas l'URL : elle contient le token
            logger.warning("Message Telegram à %s impossible : %s", op, erreur)
    return envoyes


def alerter(incident):
    """ntfy + bot Telegram + appel CallMeBot, puis WhatsApp si l'appel n'a pas marché."""
    notification_ntfy(incident)
    messages_bot_telegram(incident)
    if not appeler(incident):
        message_whatsapp(incident)


def lancer_appel(incident):
    """Lance l'alerte en arrière-plan pour ne pas ralentir l'API."""
    threading.Thread(target=alerter, args=(incident,), daemon=True).start()

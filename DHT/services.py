import logging

from .appel import lancer_appel
from .models import Incident

logger = logging.getLogger(__name__)

# Plage normale inclusive : 2 à 8 °C
TEMP_MIN = 2
TEMP_MAX = 8


def traiter_mesure(mesure):
    """Ouvre, met à jour ou clôture l'incident selon la nouvelle mesure."""
    t = mesure.temperature
    if t is None:
        return  # mesure vide : aucun changement d'état

    i = Incident.objects.filter(en_cours=True).first()

    if t < TEMP_MIN or t > TEMP_MAX:
        if i is None:
            # Hors plage et pas d'incident ouvert : on en crée un
            nouveau = Incident.objects.create(debut=mesure.date, temperature_min=t, temperature_max=t)
            # Bonus : alarme téléphone, seulement à la création de l'incident
            logger.info("Nouvel incident n°%s (%s °C) : envoi de l'alarme", nouveau.id, t)
            lancer_appel(nouveau)
        else:
            # Hors plage et incident déjà ouvert : on met à jour les extrêmes
            logger.info("Incident n°%s déjà ouvert (%s °C) : pas de nouvelle alarme", i.id, t)
            i.temperature_min = min(i.temperature_min, t)
            i.temperature_max = max(i.temperature_max, t)
            i.save()
    elif i is not None:
        # Retour à la normale : on clôture l'incident
        logger.info("Retour à la normale (%s °C) : incident n°%s clôturé", t, i.id)
        i.cloturer(mesure.date)

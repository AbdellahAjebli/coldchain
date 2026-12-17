from .appel import lancer_appel
from .models import Incident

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
            # Bonus : appel téléphonique, seulement à la création de l'incident
            lancer_appel(nouveau)
        else:
            # Hors plage et incident déjà ouvert : on met à jour les extrêmes
            i.temperature_min = min(i.temperature_min, t)
            i.temperature_max = max(i.temperature_max, t)
            i.save()
    elif i is not None:
        # Retour à la normale : on clôture l'incident
        i.cloturer(mesure.date)

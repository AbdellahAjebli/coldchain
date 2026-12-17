# Cold Chain — TP Django (surveillance d'un réfrigérateur)

Projet final qui regroupe :
- le dépôt **coldchain** (API REST Django + ESP8266/DHT11),
- l'ancien projet **IOT_MQTT** (abonné MQTT + commande de la LED),
- toutes les parties du TP *Cold_Chain_TP_final* (A, B et C),
- le dashboard dessiné au tableau (cartes Temp/Hum avec âge, gestion de l'incident avec ACK1/2/3 et commentaires, graphe température/temps, tableau date/temp).

## Lancer le projet (Windows)

```
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Puis dans `/admin/` : créer les Users `tech`, `manager`, `ceo` (prénom, nom, email, mot de passe, Staff et Superuser décochés) et un **Operateur** pour chacun avec le bon rôle (tokens Telegram fictifs).

Optionnel (MQTT) : lancer un broker Mosquitto puis `python manage.py mqtt_subscriber`.

Tests automatiques de la partie C : `python manage.py test DHT`

## Routes

| URL | Rôle |
|---|---|
| `/` | Dashboard (connexion obligatoire) |
| `/login/`, `/logout/` | Connexion / déconnexion |
| `/latest/` | Dernière mesure en JSON (404 si aucune) |
| `/graph/temp/`, `/graph/hum/` | Graphes température / humidité |
| `/incidents/` | Liste des incidents + ACK |
| `/incidents/<id>/ack/` | Acquitter (POST) |
| `/api` | Liste des mesures (connexion obligatoire) |
| `/api/post` | Envoi d'une mesure par le capteur (ouvert) |
| `/led/ON/`, `/led/OFF/` | Commande LED par MQTT (POST) |
| `/list/`, `/post/` | Anciennes routes gardées pour l'ESP8266 |

## Fichiers modifiés / ajoutés

- `DHT/models.py` : `Dht11` (température/humidité peuvent être `null`), `Incident`, `Operateur`.
- `DHT/services.py` : `traiter_mesure()` ouvre, met à jour ou clôture l'incident (plage normale 2 à 8 °C).
- `DHT/api.py` : `Dlist` protégée par `IsAuthenticated`, `Dhtviews.perform_create` appelle `traiter_mesure` dans une transaction. Les envois réels d'email/Telegram ont été retirés (règle du TP : pas de notifications réelles).
- `DHT/views.py` : dashboard, latest_json, graph_temp, graph_hum, incidents, acquitter, led.
- `DHT/templates/` : `base.html`, `login.html`, `dashboard.html`, `incidents.html`, `graph.html`.
- `DHT/management/commands/mqtt_subscriber.py` : repris de IOT_MQTT, il passe aussi par `traiter_mesure`.
- `DHT/tests.py` : tests de la séquence de validation, des ACK et des permissions.
- `db.sqlite3` n'est plus dans le dépôt (livrable : pas de base avec des comptes).

## Partie B — missions réalisées

**Mission 1 — Présentation.** Les incidents sont dans un tableau. Badge rouge « En cours » ou vert « Clôturé » avec `{% if %}`. Les ACK s'affichent Oui/Non avec le filtre `yesno:"Oui,Non"`.

**Mission 2 — Rôle.** Le prénom et le rôle sont affichés en haut de chaque page. Dans `incidents()`, on calcule `deja_acquitte` avec `getattr(i, f"ack{n}")` et le formulaire est caché si c'est vrai. Dans `acquitter()`, le serveur vérifie aussi `getattr(i, ack)` et renvoie `HttpResponseForbidden` : un POST répété ne change pas le message initial (testé : code 403).

**Mission 3 — Lectures sécurisées.** `@permission_classes([IsAuthenticated])` placé sous `@api_view` sur `Dlist`. Un visiteur anonyme reçoit 403 sur `/api`, un utilisateur connecté reçoit les données. `api/post` reste ouvert pour le capteur local.
*Pourquoi sécuriser la route capteur avant déploiement ?* Sur Internet, n'importe qui pourrait envoyer de fausses températures : créer de faux incidents, en clôturer un vrai avec une fausse valeur normale, ou remplir la base. Il faut donc authentifier le capteur (token d'API ou clé secrète dans un en-tête, HTTPS).

**Mission 4 — Indicateur.** La fonction `compteurs()` utilise `filter(en_cours=True).count()` et `filter(en_cours=False).count()`. Les compteurs sont affichés en haut du dashboard et de la page incidents.

**Bonus — Plusieurs réfrigérateurs / plusieurs opérateurs par rôle** (le modèle actuel n'est pas modifié) :

```
Refrigerateur(id, nom, emplacement, temp_min, temp_max)
Dht11(id, refrigerateur → Refrigerateur, temperature, humidity, date)
Incident(id, refrigerateur → Refrigerateur, debut, fin, en_cours, temperature_min, temperature_max, duree)
Operateur(id, user → User, role [sans unique], telephone, refrigerateurs ↔ Refrigerateur)
Acquittement(id, incident → Incident, operateur → Operateur, date, message)
        contrainte : unique (incident, operateur)
```

Les colonnes ack1/2/3 et message1/2/3 disparaissent : chaque ACK devient une ligne de `Acquittement`. On peut alors avoir plusieurs techniciens, garder la date de chaque ACK et savoir si « un ACK de chaque rôle » est atteint avec une requête.

## Partie C — validation

Séquence envoyée sur `/api/post` (quelques secondes entre chaque envoi) :

| Mesure | Résultat attendu | Validé |
|---|---|---|
| 5 °C | Aucun nouvel incident | ✅ |
| 9 °C | Ouverture : min=max=9 | ✅ |
| 11 °C | Même incident, max=11 | ✅ |
| 1 °C | Même incident, min=1 | ✅ |
| 6 °C | Clôture, durée = fin − début | ✅ |
| 2 puis 8 °C | Aucun nouvel incident | ✅ |
| 9 °C | Nouvel incident ouvert | ✅ |
| null | Aucun changement d'état | ✅ |

Vérifié aussi : les trois comptes, les messages indépendants (ACK1/2/3), la déconnexion, le 403 pour un utilisateur sans profil, et les quatre missions. Les captures sont dans le dossier `captures/`.

Limites : exercice local, un seul réfrigérateur, un compte par rôle, pas de concurrence ni de notifications Telegram réelles.

## Bonus — appel téléphonique automatique (gratuit)

Quand un **nouvel incident** est créé (température hors de 2 à 8 °C), le serveur
lance un **appel vocal Telegram** grâce au service gratuit [CallMeBot](https://www.callmebot.com/?p=5310).
Une voix lit : « Alerte chaîne du froid. Incident numéro X. Température mesurée : Y degrés… ».

- Un seul appel par incident (pas à chaque mesure).
- L'appel part en arrière-plan : l'API répond tout de suite.
- Si Internet ou CallMeBot est en panne, la mesure est quand même enregistrée.
- Code : `DHT/appel.py`, appelé dans `DHT/services.py`.

### Activation (5 minutes)

1. Installer Telegram sur le téléphone et se choisir un **nom d'utilisateur**
   (Paramètres → Modifier le profil → Nom d'utilisateur), par ex. `@monpseudo`.
2. Autoriser CallMeBot à vous appeler : dans Telegram, ouvrir **@CallMeBot_txtbot**
   et envoyer `/start` (ou se connecter sur https://api2.callmebot.com/txt/login.php).
3. Tester dans le navigateur :
   `http://api.callmebot.com/start.php?user=@monpseudo&text=Bonjour&lang=fr-FR-Standard-A`
   → le téléphone doit sonner.
4. Dans le fichier `.env` (ou la variable d'environnement), mettre :
   `CALLMEBOT_USER=@monpseudo`
5. Relancer le serveur et envoyer une température hors plage (ex. 9) sur `/api/post`.

Si `CALLMEBOT_USER` est vide, aucun appel n'est passé. Tests : `python manage.py test DHT`
(l'appel est simulé, aucun vrai appel pendant les tests).

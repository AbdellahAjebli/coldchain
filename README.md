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

## Bonus — alerte téléphonique automatique (gratuit)

Quand un **nouvel incident** est créé (température hors de 2 à 8 °C), le serveur
prévient les opérateurs gratuitement :

1. une **notification ntfy en priorité maximale** : le téléphone vibre longtemps et sonne, comme une alarme ;
2. un **message de votre propre bot Telegram** (API officielle de Telegram : gratuite, sans limite,
   toujours disponible) à chaque opérateur qui a renseigné son token et son chat_id ;
3. un **appel vocal Telegram** CallMeBot : une voix lit « Alerte chaîne du froid. Incident numéro X… » ;
4. si l'appel échoue (par ex. `Error: FLOOD`, trop d'appels sur le service gratuit, ou panne réseau),
   un **message WhatsApp** est envoyé en secours.

> CallMeBot ne propose **pas d'appel WhatsApp gratuit**, seulement des messages texte WhatsApp.
> L'appel vocal gratuit n'existe que sur Telegram.

- Une seule alerte par incident (pas à chaque mesure).
- L'alerte part en arrière-plan : l'API répond tout de suite.
- Si CallMeBot est plein (« The bot is currently full ») ou en panne, le bot Telegram marche quand même.
- Si Internet est coupé, la mesure est quand même enregistrée.
- Code : `DHT/appel.py`, appelé dans `DHT/services.py`.

### Activer la notification ntfy (vibre comme une alarme)

1. Installer l'appli **ntfy** (Play Store ou App Store), puis **+** → s'abonner au sujet `coldchain`
   (serveur `ntfy.sh`).
2. Dans `.env` : `NTFY_TOPIC=coldchain` (c'est la valeur par défaut). Le sujet doit être le même
   que dans l'appli.
3. Pour que ça sonne fort : dans l'appli, ouvrir le sujet → Paramètres → Notifications, et choisir un
   son et une vibration pour la **priorité maximale (5)**. Autoriser ntfy à ignorer « Ne pas déranger »
   et désactiver l'optimisation de batterie pour ntfy (Android).
4. Tester : `curl -H "Priority: urgent" -d "Test" ntfy.sh/coldchain` → le téléphone vibre.

> Sur ntfy.sh, un sujet est public : toute personne qui connaît le nom peut lire ou envoyer.
> Pour plus de sécurité, choisir un nom difficile à deviner (ex. `coldchain-abdel-7x9k`).

### Activer le message du bot Telegram (recommandé, toujours disponible)

1. Dans Telegram, ouvrir **@BotFather**, envoyer `/newbot`, choisir un nom puis un identifiant
   qui finit par `bot` (ex. `coldchain_alerte_bot`). BotFather donne un **token**
   du type `123456789:AAH...` : c'est le mot de passe du bot, ne le mettez pas sur GitHub.
2. Ouvrir votre nouveau bot et lui envoyer `/start` (sinon il n'a pas le droit de vous écrire).
3. Trouver votre **chat_id** : ouvrir dans le navigateur
   `https://api.telegram.org/botVOTRE_TOKEN/getUpdates` et lire le nombre après `"chat":{"id":`.
4. Tester : `https://api.telegram.org/botVOTRE_TOKEN/sendMessage?chat_id=VOTRE_CHAT_ID&text=Bonjour`
   → le message arrive sur le téléphone.
5. Dans l'admin Django (`/admin/` → Operateurs), ouvrir l'opérateur et remplir
   **Token telegram** et **Chat id telegram**. Chaque opérateur peut avoir son propre bot.

### Activer l'appel Telegram (CallMeBot)

1. Dans Telegram, se choisir un **nom d'utilisateur** (Paramètres → Modifier le profil), ex. `@monpseudo`.
2. Ouvrir **@CallMeBot_txtbot** et envoyer `/start` (ou https://api2.callmebot.com/txt/login.php).
3. Tester : `http://api.callmebot.com/start.php?user=@monpseudo&text=Bonjour&lang=fr-FR-Standard-A`
4. Dans `.env` : `CALLMEBOT_USER=@monpseudo`

### Activer le message WhatsApp de secours

1. Ouvrir https://www.callmebot.com/?p=4333 et enregistrer dans ses contacts
   le numéro du bot affiché sur la page (il commence par +34).
2. Lui envoyer sur WhatsApp : `I allow callmebot to send me messages`
3. Le bot répond avec votre **APIKEY** (sinon, réessayer 24 h plus tard).
4. Tester : `https://api.callmebot.com/whatsapp.php?phone=+212600000000&text=Bonjour&apikey=VOTRE_CLE`
5. Dans `.env` : `CALLMEBOT_WHATSAPP_PHONE=+212600000000` et `CALLMEBOT_WHATSAPP_APIKEY=VOTRE_CLE`

Relancer le serveur et envoyer une température hors plage (ex. 9) sur `/api/post`.
Si les variables sont vides, rien n'est envoyé. Tests : `python manage.py test DHT`
(les appels sont simulés avec un mock, rien n'est vraiment envoyé).

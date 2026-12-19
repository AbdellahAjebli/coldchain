# Cold Chain — TP Django (surveillance d'un réfrigérateur)

Projet final qui regroupe :
- le dépôt **coldchain** (API REST Django + ESP8266/DHT11),
- l'ancien projet **IOT_MQTT** (abonné MQTT pour recevoir les mesures ; la commande de la LED a été retirée),
- toutes les parties du TP *Cold_Chain_TP_final* (A, B et C),
- le dashboard dessiné au tableau (cartes Temp/Hum avec âge, gestion de l'incident avec ACK1/2/3 et commentaires, graphe température/temps, tableau date/temp).

## Lancer avec Docker (une seule commande)

Tout le projet tourne dans 3 conteneurs :

| Service | Rôle | Port publié |
|---|---|---|
| `web` | Django (gunicorn + fichiers statiques via WhiteNoise). Applique les migrations à chaque démarrage. | **80** |
| `mosquitto` | Broker MQTT (Mosquitto 2) où l'ESP publie ses mesures | **1883** |
| `mqtt` | `python manage.py mqtt_subscriber`, branché sur le broker `mosquitto` du compose | aucun |

La base SQLite est dans le volume Docker `sqlite_data` : elle est conservée quand on arrête, reconstruit ou relance les conteneurs.

### En local (PC avec Docker Desktop)

```
cp .env.example .env          # sous Windows : copy .env.example .env
```

Ouvrir `.env` et remplir au minimum `DJANGO_SECRET_KEY` (une longue chaîne aléatoire, par exemple `openssl rand -hex 32`).
Pour que l'ESP joigne le PC, ajouter l'IP du PC dans `DJANGO_ALLOWED_HOSTS` (ex. `localhost,127.0.0.1,192.168.1.20`).
Si le port 80 est déjà pris sur le PC, mettre par exemple `WEB_PORT=8000`.

```
docker compose up -d --build
```

Le site est alors sur `http://localhost/` (ou `http://localhost:<WEB_PORT>/`).

### Sur une VM Azure Ubuntu (compte étudiant)

1. Créer une VM **Ubuntu Server 22.04 ou 24.04** (la taille B1s suffit) avec une IP publique.
2. Dans le portail Azure : VM → **Réseau** (Networking) → **Ajouter une règle de port entrant**, et ouvrir :

   | Port | Protocole | Pour quoi |
   |---|---|---|
   | 22 | TCP | SSH (connexion à la VM) |
   | 80 | TCP | Site web Django |
   | 1883 | TCP | MQTT (l'ESP envoie ses mesures) |

3. Se connecter en SSH, cloner le dépôt et lancer le script :

   ```
   ssh <utilisateur>@<IP_PUBLIQUE_DE_LA_VM>
   git clone https://github.com/AbdellahAjebli/coldchain.git
   cd coldchain
   bash deploy.sh
   ```

`deploy.sh` installe Docker (dépôt officiel), crée `.env` avec une clé secrète aléatoire et l'IP publique de la VM dans `DJANGO_ALLOWED_HOSTS`, puis lance `docker compose up -d --build`.
On peut le relancer sans risque, par exemple après un `git pull` : `.env` et la base sont gardés.

Le site est ensuite sur `http://<IP_PUBLIQUE_DE_LA_VM>/`.

### Créer le CEO (une seule fois)

```
docker compose exec web python manage.py creer_ceo
```

(Sur la VM, juste après `deploy.sh`, il faut peut-être `sudo docker compose ...` tant qu'on ne s'est pas reconnecté en SSH.)
La suite (comptes TECH / MANAGER) se fait dans le site, comme décrit plus bas.

### IP à mettre dans l'ESP

Dans le code Arduino de l'ESP8266, le serveur MQTT est **l'IP publique de la VM Azure**, port **1883** :

```cpp
const char* mqtt_server = "20.xx.xx.xx";   // IP publique de la VM (en local : IP du PC)
const int   mqtt_port   = 1883;
// topic : sensors/esp8266-001/dht11   message : {"temperature":12.8,"humidity":59.2}
```

En local, mettre l'IP du PC sur le Wi-Fi (`ipconfig`), pas `localhost`.
Si l'ESP envoie en HTTP plutôt qu'en MQTT : `POST http://<IP>/api/post` (port 80, plus 8000).

Test sans ESP, depuis la VM :

```
docker compose exec mosquitto mosquitto_pub -h localhost -t sensors/esp8266-001/dht11 -m '{"temperature": 5.2, "humidity": 60}'
docker compose logs mqtt          # doit afficher « Mesure enregistrée : 5.2 °C / 60 % »
```

### Commandes utiles

| Commande | Effet |
|---|---|
| `docker compose ps` | État des conteneurs |
| `docker compose logs -f web` (ou `mqtt`, `mosquitto`) | Voir les logs |
| `docker compose restart mqtt` | Relancer le subscriber |
| `git pull && docker compose up -d --build` | Mettre à jour le code |
| `docker compose down` | Tout arrêter (la base est gardée) |
| `docker compose down -v` | Tout arrêter **et effacer la base** |
| `docker compose exec web python manage.py test DHT` | Lancer les tests dans le conteneur |

**Sécurité** : le broker accepte les connexions sans mot de passe (`mosquitto/mosquitto.conf`) et `/api/post` est ouvert, comme dans le TP.
Sur une IP publique, n'importe qui peut donc envoyer de fausses mesures : voir la remarque de la Mission 3 plus bas.

## Lancer le projet sans Docker (Windows)

### 1. Installation

```
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python manage.py migrate
```

### 2. Créer le CEO (une seule fois)

Le **CEO** est l'administrateur de l'application : c'est lui qui crée et gère les comptes TECH et MANAGER.
Il n'y a qu'**un seul CEO** (contrainte `un_seul_ceo` en base de données).

```
python manage.py creer_ceo
```

La commande demande le nom d'utilisateur, le téléphone et le mot de passe (tapé au clavier, jamais écrit dans le code).
Le compte CEO n'est **pas** superutilisateur : ses droits viennent de son rôle CEO.
Si un CEO existe déjà, la commande refuse d'en créer un deuxième.

**Compte déjà existant** (par exemple créé avant avec `createsuperuser`) : lancer `creer_ceo` avec ce même nom.
La commande demande confirmation (`o`), puis lui donne le rôle CEO. Son mot de passe ne change pas.

```
python manage.py creer_ceo
Nom d'utilisateur du CEO : abdellah
Téléphone : 0687654321
Le compte abdellah existe déjà (aucun rôle actuellement). Lui donner le rôle CEO ? (o/n) : o
```

Se déconnecter puis se reconnecter : le menu **Comptes** apparaît.
Tant qu'un compte n'a pas de rôle, un bandeau rouge l'explique en haut de chaque page.

`createsuperuser` reste possible pour l'interface technique `/admin/` de Django, mais un superutilisateur sans rôle CEO n'a pas accès à la page **Comptes**.

### 3. Lancer le serveur

```
python manage.py runserver 0.0.0.0:8000
```

`0.0.0.0` permet à l'ESP (sur le même Wi-Fi) de joindre le PC. Ajouter l'adresse IP du PC dans `DJANGO_ALLOWED_HOSTS`, par exemple :

```
set DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.20
python manage.py runserver 0.0.0.0:8000
```

### 4. Créer les comptes TECH et MANAGER

Se connecter avec le CEO sur `http://localhost:8000/login/`, puis menu **Comptes** → **+ Nouveau compte** :
nom d'utilisateur, mot de passe, prénom/nom, rôle (**TECH** ou **MANAGER**) et téléphone.
Le profil `Operateur` est créé automatiquement avec le rôle choisi. Il n'y a pas d'inscription publique.

- **Plusieurs** comptes TECH et MANAGER sont autorisés. Le rôle CEO n'est pas proposé dans le formulaire.
- **Modifier** permet de changer le nom, le rôle (TECH ↔ MANAGER), le téléphone ou le mot de passe (laisser vide pour le garder).
- **Désactiver / Activer** bloque ou rétablit la connexion. Un compte désactivé voit « Votre compte est désactivé » sur la page de connexion.
- Le compte CEO ne peut être ni modifié ni désactivé depuis cette page.
- Un TECH ou un MANAGER qui ouvre `/comptes/` reçoit « Accès refusé » (403), et le menu **Comptes** n'apparaît pas pour lui.
- Un utilisateur connecté sans profil `Operateur` voit un message lui demandant de contacter le CEO (page incidents).

Chaque utilisateur se connecte ensuite sur `/login/` avec l'identifiant et le mot de passe donnés par le CEO.

**Acquittements** : TECH = ACK1, MANAGER = ACK2, CEO = ACK3. Les trois sont indépendants et un ACK ne clôture jamais l'incident.
Avec plusieurs TECH (ou MANAGER), l'ACK est celui du **rôle** : le premier TECH qui acquitte remplit ACK1/message1, un autre TECH reçoit ensuite « déjà acquitté par votre rôle ».

### 5. Recevoir les mesures de l'ESP

Le code Arduino n'est pas dans le dépôt. Le moniteur série de l'ESP (NodeMCU) montre qu'il **publie en MQTT** sur
`sensors/esp8266-001/dht11` toutes les 5 secondes, avec `{"temperature":12.8,"humidity":59.2}`.
C'est donc le mode **b) MQTT** ci-dessous qu'il faut utiliser. Le mode HTTP reste disponible.

**a) HTTP** — si un ESP envoie en HTTP :

```
POST http://<IP_DU_PC>:8000/api/post        (ou l'ancienne route /post/)
Content-Type: application/json

{"temperature": 5.2, "humidity": 60}
```

Réponse attendue : `201 Created`. Test sans ESP (PowerShell) :

```
curl.exe -X POST http://127.0.0.1:8000/api/post -H "Content-Type: application/json" -d "{\"temperature\": 5.2, \"humidity\": 60}"
```

**b) MQTT (mode utilisé par l'ESP)** — démarrer Mosquitto, puis **dans un second terminal**, une seule fois :

```
python manage.py mqtt_subscriber
```

Topic : `sensors/<id>/dht11` (ex. `sensors/esp8266-001/dht11`), message : `{"temperature": 5.2, "humidity": 60}`.
Test sans ESP : `mosquitto_pub -h 127.0.0.1 -t sensors/esp8266-001/dht11 -m "{\"temperature\": 5.2, \"humidity\": 60}"`

**Important** : il faut donc **deux terminaux ouverts en même temps** (avec le venv activé dans chacun) :

| Terminal 1 | Terminal 2 |
|---|---|
| `python manage.py runserver` | `python manage.py mqtt_subscriber` |

Si le dashboard affiche « Données anciennes » ou « Aucune donnée », c'est que le terminal 2 n'est pas lancé,
que Mosquitto est arrêté, ou que l'ESP ne publie plus. Le dashboard affiche alors un encadré avec ces vérifications.

Le subscriber n'est **pas** lancé automatiquement par `runserver` (pas de doublon). Il ne fait que recevoir les mesures, il ne commande aucune LED.

### 6. Dashboard en temps réel

Le dashboard interroge `/live/` toutes les 3 secondes (sans recharger la page) et met à jour : température, humidité, heure de réception, tableau des 20 dernières mesures et graphe.
Le badge **Capteur ESP** indique :

- vert « Connecté » : dernière mesure reçue il y a moins de 60 s ;
- orange « Données anciennes » : plus de 60 s sans mesure ;
- rouge « Aucune donnée reçue ».

Le délai se change avec la variable d'environnement `ESP_DELAI_HORS_LIGNE` (en secondes), par exemple si l'ESP envoie une mesure toutes les 2 minutes.

### Tests

```
python manage.py test DHT
```

## Routes

| URL | Rôle |
|---|---|
| `/` | Dashboard (connexion obligatoire) |
| `/login/`, `/logout/` | Connexion / déconnexion |
| `/latest/` | Dernière mesure en JSON (404 si aucune) |
| `/live/` | Dernières valeurs + état de l'ESP en JSON (utilisé par le dashboard) |
| `/comptes/` | Liste des comptes (CEO uniquement) |
| `/comptes/nouveau/` | Créer un compte + son profil Operateur |
| `/comptes/<id>/` | Modifier un compte (rôle, mot de passe, actif) |
| `/comptes/<id>/activer/` | Activer / désactiver un compte (POST) |
| `/graph/temp/`, `/graph/hum/` | Graphes température / humidité |
| `/incidents/` | Liste des incidents + ACK |
| `/incidents/<id>/ack/` | Acquitter (POST) |
| `/api` | Liste des mesures (connexion obligatoire) |
| `/api/post` | Envoi d'une mesure par le capteur (ouvert) |
| `/list/`, `/post/` | Anciennes routes gardées pour l'ESP8266 |

## Fichiers modifiés / ajoutés

- `DHT/models.py` : `Dht11` (température/humidité peuvent être `null`), `Incident`, `Operateur` (plusieurs TECH/MANAGER, un seul CEO).
- `DHT/services.py` : `traiter_mesure()` ouvre, met à jour ou clôture l'incident (plage normale 2 à 8 °C).
- `DHT/api.py` : `Dlist` protégée par `IsAuthenticated`, `Dhtviews.perform_create` appelle `traiter_mesure` dans une transaction. Les envois réels d'email/Telegram ont été retirés (règle du TP : pas de notifications réelles).
- `DHT/views.py` : dashboard, latest_json, live_json, graph_temp, graph_hum, incidents, acquitter, gestion des comptes réservée au CEO (comptes, creer_compte, modifier_compte, activer_compte).
- `DHT/migrations/0004_un_seul_ceo.py` : retire `unique=True` sur le rôle et ajoute la contrainte `un_seul_ceo` (index unique partiel : un seul CEO).
- `DHT/management/commands/creer_ceo.py` : création sûre du premier CEO (mot de passe demandé au clavier), ou promotion d'un compte existant après confirmation.
- `DHT/forms.py` : `ConnexionForm` (message « compte désactivé ») et `CompteForm` (création/modification d'un compte TECH ou MANAGER).
- `DHT/templates/` : `base.html`, `login.html`, `dashboard.html`, `incidents.html`, `graph.html`, `comptes.html`, `compte_form.html`, `refuse.html`.
- `DHT/management/commands/mqtt_subscriber.py` : repris de IOT_MQTT, il passe aussi par `traiter_mesure` (réception uniquement).
- `DHT/tests.py` : tests de la séquence de validation, des ACK, des permissions, de la gestion des comptes et de la réception des mesures (HTTP et MQTT).
- La commande de la LED par MQTT (vue `led`, route `/led/...`, boutons du dashboard) a été retirée.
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
Operateur(id, user → User, role [un seul CEO], telephone, refrigerateurs ↔ Refrigerateur)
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

Limites : exercice local, un seul réfrigérateur, un ACK par rôle (même avec plusieurs TECH/MANAGER), pas de concurrence.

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

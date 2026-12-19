"""Tests de la partie C. Lancement : python manage.py test DHT"""
from datetime import timedelta
from io import StringIO
from unittest.mock import MagicMock, Mock, patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from . import appel
from .appel import alerter, notification_ntfy
from .models import Dht11, Incident, Operateur

# Aucune vraie alerte (ntfy, Telegram, CallMeBot) pendant les tests :
# lancer_appel est remplacé par un mock pour tout le fichier.
_sans_alerte = patch("DHT.services.lancer_appel")


def setUpModule():
    _sans_alerte.start()


def tearDownModule():
    _sans_alerte.stop()


class ColdChainTests(TestCase):
    def setUp(self):
        # jamais de vraie alerte pendant ces tests
        p = patch("DHT.services.lancer_appel")
        p.start()
        self.addCleanup(p.stop)
        # Trois comptes, un par rôle (+ un compte sans profil)
        for nom, role in [("tech", "TECH"), ("manager", "MANAGER"), ("ceo", "CEO")]:
            u = User.objects.create_user(nom, password="motdepasse123", first_name=nom.title())
            Operateur.objects.create(user=u, role=role, telephone="0600000000")
        User.objects.create_user("visiteur", password="motdepasse123")

    def envoyer(self, temp):
        return self.client.post("/api/post", {"temperature": temp, "humidity": 50},
                                content_type="application/json")

    def test_sequence_partie_c(self):
        self.envoyer(5)
        self.assertEqual(Incident.objects.count(), 0)          # 5 : aucun incident

        self.envoyer(9)
        i = Incident.objects.get()
        self.assertTrue(i.en_cours)
        self.assertEqual((i.temperature_min, i.temperature_max), (9, 9))  # ouverture

        self.envoyer(11)
        i.refresh_from_db()
        self.assertEqual(i.temperature_max, 11)                 # même incident, max=11

        self.envoyer(1)
        i.refresh_from_db()
        self.assertEqual(i.temperature_min, 1)                  # même incident, min=1

        self.envoyer(6)
        i.refresh_from_db()
        self.assertFalse(i.en_cours)                            # clôture
        self.assertEqual(i.duree, i.fin - i.debut)

        self.envoyer(2)
        self.envoyer(8)
        self.assertEqual(Incident.objects.count(), 1)           # 2 et 8 sont normaux

        self.envoyer(9)
        self.assertEqual(Incident.objects.filter(en_cours=True).count(), 1)  # nouvel incident

        r = self.envoyer(None)                                   # null
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Incident.objects.count(), 2)
        self.assertEqual(Incident.objects.filter(en_cours=True).count(), 1)

    def test_pages_protegees(self):
        self.assertRedirects(self.client.get("/"), "/login/?next=/")
        self.assertEqual(self.client.get("/api").status_code, 403)   # mission 3
        self.client.login(username="tech", password="motdepasse123")
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/api").status_code, 200)

    def test_utilisateur_sans_profil(self):
        self.client.login(username="visiteur", password="motdepasse123")
        self.assertEqual(self.client.get("/incidents/").status_code, 403)

    def test_trois_ack_independants(self):
        self.envoyer(9)
        i = Incident.objects.get()
        for nom, texte in [("tech", "Intervention prévue"), ("manager", "Vu"), ("ceo", "OK")]:
            self.client.login(username=nom, password="motdepasse123")
            self.client.post(f"/incidents/{i.pk}/ack/", {"message": texte})
        i.refresh_from_db()
        self.assertTrue(i.ack1 and i.ack2 and i.ack3)
        self.assertEqual(i.message1, "Intervention prévue")
        self.assertTrue(i.en_cours)          # un ACK ne clôture pas l'incident
        self.assertIsNone(i.fin)

    def test_ack_une_seule_fois(self):
        self.envoyer(9)
        i = Incident.objects.get()
        self.client.login(username="tech", password="motdepasse123")
        self.client.post(f"/incidents/{i.pk}/ack/", {"message": "Premier"})
        r = self.client.post(f"/incidents/{i.pk}/ack/", {"message": "Second"})
        self.assertEqual(r.status_code, 403)                     # mission 2
        i.refresh_from_db()
        self.assertEqual(i.message1, "Premier")

    def test_compteurs(self):
        self.client.login(username="tech", password="motdepasse123")
        self.envoyer(9)
        self.assertEqual(self.client.get("/incidents/").context["nb_ouverts"], 1)
        self.envoyer(5)
        r = self.client.get("/incidents/")
        self.assertEqual((r.context["nb_ouverts"], r.context["nb_clotures"]), (0, 1))



def reponse(texte):
    """Fausse réponse HTTP de CallMeBot (utilisée avec mock)."""
    r = MagicMock()
    r.__enter__.return_value.read.return_value = texte.encode()
    return r


SUCCES = "Autorization OK\nStarting Telegram Audio Call.\nScript started!\nEnd."
FLOOD = "Autorization OK\nError: FLOOD - Too many users making calls at this time.\nEnd."


@override_settings(CALLMEBOT_USER="@test_user", CALLMEBOT_WHATSAPP_PHONE="+212600000000",
                   CALLMEBOT_WHATSAPP_APIKEY="123456", NTFY_TOPIC="")
class AlerteTelephoniqueTests(TestCase):
    """Bonus : alerte CallMeBot. Le réseau est simulé (mock), aucun vrai appel."""

    def setUp(self):
        self.incident = Incident.objects.create(debut=timezone.now(),
                                                temperature_min=9.5, temperature_max=9.5)

    def envoyer(self, temp):
        return self.client.post("/api/post", {"temperature": temp, "humidity": 50},
                                content_type="application/json")

    def urls(self, urlopen):
        return [urlparse(c.args[0]) for c in urlopen.call_args_list]

    @patch("DHT.services.lancer_appel")
    def test_alerte_seulement_a_la_creation(self, lancer_appel):
        self.incident.cloturer(timezone.now())
        for t in [5, 9, 11, 1, 6]:        # 1 seul incident ouvert puis clôturé
            self.envoyer(t)
        self.assertEqual(lancer_appel.call_count, 1)
        self.envoyer(12)                   # nouvel incident = nouvelle alerte
        self.assertEqual(lancer_appel.call_count, 2)

    @patch("DHT.appel.urlopen", return_value=reponse(SUCCES))
    def test_appel_telegram_ok_pas_de_whatsapp(self, urlopen):
        alerter(self.incident)
        (url,) = self.urls(urlopen)        # une seule requête : l'appel
        params = parse_qs(url.query)
        self.assertEqual(url.path, "/start.php")
        self.assertEqual(params["user"], ["@test_user"])
        self.assertEqual(params["lang"], ["fr-FR-Standard-A"])
        self.assertIn("9.5 degrés", params["text"][0])

    @patch("DHT.appel.urlopen", side_effect=[reponse(FLOOD), reponse("Message queued")])
    def test_flood_telegram_donc_whatsapp(self, urlopen):
        alerter(self.incident)
        appel, whatsapp = self.urls(urlopen)
        self.assertEqual(appel.path, "/start.php")
        self.assertEqual(whatsapp.path, "/whatsapp.php")
        params = parse_qs(whatsapp.query)
        self.assertEqual(params["phone"], ["+212600000000"])
        self.assertEqual(params["apikey"], ["123456"])
        self.assertIn("Incident numéro", params["text"][0])

    @patch("DHT.appel.urlopen", side_effect=OSError("réseau coupé"))
    def test_panne_reseau_ne_casse_pas_l_api(self, urlopen):
        self.incident.cloturer(timezone.now())
        # on remet la vraie fonction (le fichier la remplace par un mock)
        with patch("DHT.services.lancer_appel", appel.lancer_appel), \
                patch("DHT.appel.threading.Thread") as Thread:
            # on exécute le "thread" tout de suite pour tester l'erreur réseau
            Thread.side_effect = lambda target, args, daemon: Mock(start=lambda: target(*args))
            r = self.envoyer(9)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Incident.objects.filter(en_cours=True).count(), 1)
        self.assertEqual(urlopen.call_count, 2)   # appel raté puis WhatsApp raté, sans erreur

    @patch("DHT.appel.urlopen", return_value=reponse(SUCCES))
    def test_message_bot_telegram_aux_operateurs(self, urlopen):
        u = User.objects.create_user("tech", password="motdepasse123")
        Operateur.objects.create(user=u, role="TECH", telephone="0600000000",
                                 token_telegram="111:ABC", chat_id_telegram="42")
        u2 = User.objects.create_user("ceo", password="motdepasse123")
        Operateur.objects.create(user=u2, role="CEO", telephone="0600000001")  # pas de bot
        alerter(self.incident)
        bot, appel = self.urls(urlopen)    # 1 message bot (seul le tech a un bot) + l'appel
        self.assertEqual(bot.netloc, "api.telegram.org")
        self.assertEqual(bot.path, "/bot111:ABC/sendMessage")
        self.assertEqual(parse_qs(bot.query)["chat_id"], ["42"])
        self.assertEqual(appel.path, "/start.php")

    @override_settings(NTFY_TOPIC="coldchain")
    @patch("DHT.appel.urlopen", return_value=reponse(SUCCES))
    def test_notification_ntfy_priorite_max(self, urlopen):
        alerter(self.incident)
        req = urlopen.call_args_list[0].args[0]     # ntfy part en premier
        self.assertEqual(req.full_url, "https://ntfy.sh/coldchain")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.get_header("Priority"), "urgent")
        self.assertIn("Incident numéro", req.data.decode())

    @override_settings(NTFY_TOPIC="coldchain")
    @patch("DHT.appel.urlopen", side_effect=OSError("réseau coupé"))
    def test_ntfy_en_panne_pas_d_erreur(self, urlopen):
        self.assertFalse(notification_ntfy(self.incident))

    @override_settings(CALLMEBOT_USER="", CALLMEBOT_WHATSAPP_PHONE="", CALLMEBOT_WHATSAPP_APIKEY="")
    @patch("DHT.appel.urlopen")
    def test_pas_configure_pas_d_alerte(self, urlopen):
        alerter(self.incident)
        urlopen.assert_not_called()


class GestionComptesTests(TestCase):
    def setUp(self):
        ceo = User.objects.create_user("ceo", password="motdepasse123")
        Operateur.objects.create(user=ceo, role="CEO", telephone="0600000003")
        u = User.objects.create_user("tech", password="motdepasse123")
        Operateur.objects.create(user=u, role="TECH", telephone="0600000000")
        u = User.objects.create_user("manager", password="motdepasse123")
        Operateur.objects.create(user=u, role="MANAGER", telephone="0600000002")

    def nouveau_compte(self, **modif):
        donnees = {"username": "tech2", "first_name": "Sara", "last_name": "Alami",
                   "password": "Frigo-2026!", "role": "TECH",
                   "telephone": "0611111111", "is_active": "on"}
        donnees.update(modif)
        return self.client.post("/comptes/nouveau/", donnees)

    def test_tech_et_manager_ne_gerent_pas_les_comptes(self):
        tech = User.objects.get(username="tech")
        for nom in ["tech", "manager"]:
            self.client.login(username=nom, password="motdepasse123")
            self.assertEqual(self.client.get("/comptes/").status_code, 403)
            self.assertEqual(self.nouveau_compte().status_code, 403)
            r = self.client.post(f"/comptes/{tech.pk}/", {"username": "tech", "role": "MANAGER",
                                                          "telephone": "0600000000", "is_active": "on"})
            self.assertEqual(r.status_code, 403)
            self.assertEqual(self.client.post(f"/comptes/{tech.pk}/activer/").status_code, 403)
        self.assertFalse(User.objects.filter(username="tech2").exists())
        tech.refresh_from_db()
        self.assertEqual(tech.operateur.role, "TECH")
        self.assertTrue(tech.is_active)

    def test_superutilisateur_sans_role_ceo_refuse(self):
        # Les droits viennent du rôle CEO, pas de is_superuser
        User.objects.create_superuser("root", password="motdepasse123")
        self.client.login(username="root", password="motdepasse123")
        self.assertEqual(self.client.get("/comptes/").status_code, 403)

    def test_anonyme_redirige_vers_login(self):
        self.assertRedirects(self.client.get("/comptes/"), "/login/?next=/comptes/")

    def test_ceo_cree_plusieurs_tech_et_manager(self):
        self.client.login(username="ceo", password="motdepasse123")
        self.assertEqual(self.client.get("/comptes/").status_code, 200)
        self.assertRedirects(self.nouveau_compte(), "/comptes/")
        self.assertRedirects(self.nouveau_compte(username="manager2", role="MANAGER"), "/comptes/")
        self.assertEqual(Operateur.objects.filter(role="TECH").count(), 2)
        self.assertEqual(Operateur.objects.filter(role="MANAGER").count(), 2)
        u = User.objects.get(username="tech2")
        self.assertTrue(u.check_password("Frigo-2026!"))
        self.assertFalse(u.is_staff or u.is_superuser)
        self.assertEqual(u.operateur.telephone, "0611111111")
        # Le nouveau compte peut se connecter et voir les incidents
        self.client.logout()
        self.assertTrue(self.client.login(username="tech2", password="Frigo-2026!"))
        self.assertEqual(self.client.get("/incidents/").status_code, 200)

    def test_second_ceo_refuse(self):
        self.client.login(username="ceo", password="motdepasse123")
        r = self.nouveau_compte(role="CEO")
        self.assertEqual(r.status_code, 200)  # formulaire réaffiché : CEO n'est pas un choix
        self.assertFalse(User.objects.filter(username="tech2").exists())
        # Promouvoir un TECH en CEO est refusé aussi
        tech = User.objects.get(username="tech")
        self.client.post(f"/comptes/{tech.pk}/", {"username": "tech", "role": "CEO",
                                                  "telephone": "0600000000", "is_active": "on"})
        self.assertEqual(Operateur.objects.filter(role="CEO").count(), 1)
        # Et la base de données refuse un second CEO
        autre = User.objects.create_user("ceo2", password="motdepasse123")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Operateur.objects.create(user=autre, role="CEO", telephone="0")

    def test_ceo_ne_peut_pas_etre_desactive_ni_modifie(self):
        self.client.login(username="ceo", password="motdepasse123")
        ceo = User.objects.get(username="ceo")
        self.assertEqual(self.client.post(f"/comptes/{ceo.pk}/activer/").status_code, 403)
        r = self.client.post(f"/comptes/{ceo.pk}/", {"username": "ceo", "role": "TECH",
                                                     "telephone": "0", "is_active": ""})
        self.assertEqual(r.status_code, 403)
        ceo.refresh_from_db()
        self.assertTrue(ceo.is_active)
        self.assertEqual(ceo.operateur.role, "CEO")

    def test_ceo_modifie_role_et_desactive(self):
        self.client.login(username="ceo", password="motdepasse123")
        tech = User.objects.get(username="tech")
        r = self.client.post(f"/comptes/{tech.pk}/", {"username": "tech", "role": "MANAGER",
                                                      "telephone": "0622222222"})
        self.assertRedirects(r, "/comptes/")
        tech.refresh_from_db()
        self.assertEqual(tech.operateur.role, "MANAGER")
        self.assertFalse(tech.is_active)                    # case "actif" décochée
        self.assertTrue(tech.check_password("motdepasse123"))  # mot de passe inchangé

        # Un compte désactivé reçoit un message clair à la connexion
        self.client.logout()
        r = self.client.post("/login/", {"username": "tech", "password": "motdepasse123"})
        self.assertContains(r, "compte est désactivé")

    def test_bouton_activer_desactiver(self):
        self.client.login(username="ceo", password="motdepasse123")
        tech = User.objects.get(username="tech")
        self.client.post(f"/comptes/{tech.pk}/activer/")
        tech.refresh_from_db()
        self.assertFalse(tech.is_active)
        self.client.post(f"/comptes/{tech.pk}/activer/")
        tech.refresh_from_db()
        self.assertTrue(tech.is_active)

    def test_ajout_profil_a_un_compte_sans_profil(self):
        u = User.objects.create_user("nouveau", password="motdepasse123")
        self.client.login(username="ceo", password="motdepasse123")
        self.client.post(f"/comptes/{u.pk}/", {"username": "nouveau", "role": "MANAGER",
                                               "telephone": "0633333333", "is_active": "on"})
        self.assertEqual(Operateur.objects.get(user=u).role, "MANAGER")

    def test_message_sans_profil(self):
        User.objects.create_user("visiteur", password="motdepasse123")
        self.client.login(username="visiteur", password="motdepasse123")
        r = self.client.get("/incidents/")
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, "pas de profil Operateur", status_code=403)

    def test_deux_tech_partagent_ack1(self):
        # Plusieurs TECH : ACK1 est celui du rôle TECH, le premier TECH qui acquitte le remplit.
        u = User.objects.create_user("tech2", password="motdepasse123")
        Operateur.objects.create(user=u, role="TECH", telephone="0611111111")
        self.client.post("/api/post", {"temperature": 9, "humidity": 50},
                         content_type="application/json")
        i = Incident.objects.get()
        self.client.login(username="tech", password="motdepasse123")
        self.client.post(f"/incidents/{i.pk}/ack/", {"message": "Premier TECH"})
        self.client.login(username="tech2", password="motdepasse123")
        r = self.client.post(f"/incidents/{i.pk}/ack/", {"message": "Second TECH"})
        self.assertEqual(r.status_code, 403)
        i.refresh_from_db()
        self.assertEqual(i.message1, "Premier TECH")
        self.assertFalse(i.ack2 or i.ack3)   # ACK2 (MANAGER) et ACK3 (CEO) restent indépendants
        self.assertTrue(i.en_cours)


class CommandeCreerCeoTests(TestCase):
    @patch("DHT.management.commands.creer_ceo.getpass", return_value="Frigo-2026!")
    def test_creer_ceo(self, _):
        call_command("creer_ceo", username="patron", telephone="0600000003", stdout=StringIO())
        u = User.objects.get(username="patron")
        self.assertEqual(u.operateur.role, "CEO")
        self.assertFalse(u.is_superuser or u.is_staff)
        self.assertTrue(u.check_password("Frigo-2026!"))
        # Une deuxième exécution est refusée
        with self.assertRaises(CommandError):
            call_command("creer_ceo", username="autre", telephone="0", stdout=StringIO())


class MesuresEspTests(TestCase):
    def setUp(self):
        User.objects.create_user("tech", password="motdepasse123")
        self.client.login(username="tech", password="motdepasse123")

    def test_aucune_mesure(self):
        d = self.client.get("/live/").json()
        self.assertEqual(d["etat"], "aucune")
        self.assertEqual(d["mesures"], [])
        self.assertIsNone(d["age_temp"])
        self.assertIsNone(d["age_hum"])

    def test_mesure_http_enregistree_et_retournee(self):
        # Même requête que l'ESP : POST JSON sur /api/post (ou /post/)
        r = self.client.post("/post/", {"temperature": 4.5, "humidity": 61},
                             content_type="application/json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Dht11.objects.count(), 1)

        d = self.client.get("/live/").json()
        self.assertEqual(d["etat"], "connecte")
        self.assertEqual((d["temperature"], d["humidity"]), (4.5, 61))
        self.assertEqual(len(d["mesures"]), 1)
        self.assertEqual(self.client.get("/api").json()["data"][0]["temperature"], 4.5)
        r = self.client.get("/graph/temp/")
        self.assertEqual(r.context["points"][0]["valeur"], 4.5)

    def test_donnees_anciennes(self):
        m = Dht11.objects.create(temperature=5, humidity=50)
        Dht11.objects.filter(pk=m.pk).update(date=timezone.now() - timedelta(minutes=10))
        self.assertEqual(self.client.get("/live/").json()["etat"], "ancienne")

    def test_age_temperature_et_humidite(self):
        # La dernière humidité vient d'une mesure plus ancienne que la dernière température
        ancienne = Dht11.objects.create(temperature=5, humidity=50)
        Dht11.objects.filter(pk=ancienne.pk).update(date=timezone.now() - timedelta(minutes=5))
        Dht11.objects.create(temperature=6, humidity=None)
        d = self.client.get("/live/").json()
        self.assertLess(d["age_temp"], 10)
        self.assertGreaterEqual(d["age_hum"], 300)
        self.assertIsNotNone(d["heure_temp"])
        self.assertIsNotNone(d["heure_hum"])

    def test_mesure_mqtt_enregistree(self):
        # Simule un message reçu par le subscriber MQTT
        from types import SimpleNamespace
        from DHT.management.commands.mqtt_subscriber import on_message
        on_message(None, None, SimpleNamespace(payload=b'{"temperature": 9, "humidity": 55}'))
        self.assertEqual(Dht11.objects.get().temperature, 9)
        self.assertEqual(Incident.objects.filter(en_cours=True).count(), 1)

    def test_dashboard_sans_commande_led(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "LED")


class PromotionCeoTests(TestCase):
    def test_promouvoir_compte_existant(self):
        # Cas réel : un superutilisateur créé avec createsuperuser, sans profil
        u = User.objects.create_superuser("abdellah", password="motdepasse123")
        self.client.login(username="abdellah", password="motdepasse123")
        r = self.client.get("/")
        self.assertContains(r, "python manage.py creer_ceo")      # explication affichée
        self.assertContains(self.client.get("/comptes/"), "creer_ceo", status_code=403)

        with patch("builtins.input", return_value="o"):
            call_command("creer_ceo", username="abdellah", telephone="0687654321", stdout=StringIO())
        self.assertEqual(Operateur.objects.get(user=u).role, "CEO")
        u.refresh_from_db()
        self.assertTrue(u.check_password("motdepasse123"))         # mot de passe inchangé
        self.assertEqual(self.client.get("/comptes/").status_code, 200)
        self.assertContains(self.client.get("/"), 'href="/comptes/"')  # menu Comptes visible

    def test_promotion_annulee(self):
        u = User.objects.create_user("tech", password="motdepasse123")
        Operateur.objects.create(user=u, role="TECH", telephone="0")
        with patch("builtins.input", return_value="n"), self.assertRaises(CommandError):
            call_command("creer_ceo", username="tech", telephone="0", stdout=StringIO())
        self.assertEqual(Operateur.objects.get(user=u).role, "TECH")


class SurveillanceFiltreCsvTests(TestCase):
    """Surveillance : filtre du graphe et téléchargement des mesures en CSV."""

    def setUp(self):
        u = User.objects.create_user("tech", password="motdepasse123")
        Operateur.objects.create(user=u, role="TECH", telephone="0600000000")
        self.client.login(username="tech", password="motdepasse123")
        maintenant = timezone.now()
        # Une mesure récente, une d'il y a 3 jours, une d'il y a 20 jours
        for temp, age in [(4.0, timedelta(minutes=5)), (6.0, timedelta(days=3)), (9.0, timedelta(days=20))]:
            m = Dht11.objects.create(temperature=temp, humidity=50)
            Dht11.objects.filter(pk=m.pk).update(date=maintenant - age)

    def valeurs(self, url):
        return [p["valeur"] for p in self.client.get(url).context["points"]]

    def test_sans_filtre_dernieres_mesures(self):
        self.assertEqual(self.valeurs("/graph/temp/"), [9.0, 6.0, 4.0])

    def test_filtre_par_periode(self):
        self.assertEqual(self.valeurs("/graph/temp/?periode=24h"), [4.0])
        self.assertEqual(self.valeurs("/graph/temp/?periode=7j"), [6.0, 4.0])
        self.assertEqual(self.valeurs("/graph/hum/?periode=30j"), [50, 50, 50])

    def test_filtre_par_dates(self):
        aujourdhui = timezone.localdate()
        debut = (aujourdhui - timedelta(days=5)).isoformat()
        fin = (aujourdhui - timedelta(days=1)).isoformat()
        self.assertEqual(self.valeurs(f"/graph/temp/?debut={debut}&fin={fin}"), [6.0])
        # La date de fin est incluse
        self.assertEqual(self.valeurs(f"/graph/temp/?debut={debut}&fin={aujourdhui.isoformat()}"), [6.0, 4.0])

    def test_dates_invalides(self):
        r = self.client.get("/graph/temp/?debut=2026-12-10&fin=2026-12-01")
        self.assertContains(r, "La date de fin doit être après la date de début.")
        self.assertEqual(r.context["points"], [])
        self.assertEqual(self.client.get("/mesures.csv?debut=pas-une-date").status_code, 400)

    def test_csv_respecte_le_filtre(self):
        r = self.client.get("/mesures.csv?periode=7j")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment", r["Content-Disposition"])
        lignes = r.content.decode("utf-8-sig").strip().splitlines()
        self.assertEqual(lignes[0], "id;date;temperature_c;humidite_pct")
        self.assertEqual([l.split(";")[2] for l in lignes[1:]], ["6.0", "4.0"])

    def test_csv_mesure_vide(self):
        Dht11.objects.create(temperature=None, humidity=None)
        lignes = self.client.get("/mesures.csv?periode=1h").content.decode("utf-8-sig").splitlines()
        self.assertTrue(lignes[-1].endswith(";;"))

    def test_lien_csv_reprend_le_filtre(self):
        self.assertContains(self.client.get("/graph/temp/?periode=24h"), "/mesures.csv?periode=24h")

    def test_csv_reserve_aux_connectes(self):
        self.client.logout()
        self.assertEqual(self.client.get("/mesures.csv").status_code, 302)


class ExportIncidentsCsvTests(TestCase):
    """Gestion d'incidents : export de l'historique en CSV."""

    def setUp(self):
        u = User.objects.create_user("manager", password="motdepasse123")
        Operateur.objects.create(user=u, role="MANAGER", telephone="0600000000")
        User.objects.create_user("visiteur", password="motdepasse123")
        debut = timezone.now() - timedelta(hours=1)
        i = Incident.objects.create(debut=debut, temperature_min=9, temperature_max=11,
                                    ack2=True, message2="=porte ouverte")
        i.cloturer(debut + timedelta(minutes=30))

    def test_export_incidents(self):
        self.client.login(username="manager", password="motdepasse123")
        r = self.client.get("/incidents.csv")
        self.assertEqual(r.status_code, 200)
        lignes = r.content.decode("utf-8-sig").strip().splitlines()
        self.assertTrue(lignes[0].startswith("id;etat;debut;fin;duree"))
        champs = lignes[1].split(";")
        self.assertEqual(champs[1], "clôturé")
        self.assertEqual(champs[4], "0:30:00")
        # ACK manager + message protégé contre l'interprétation en formule
        self.assertEqual(champs[9:11], ["oui", "'=porte ouverte"])

    def test_export_refuse_sans_profil(self):
        self.client.login(username="visiteur", password="motdepasse123")
        self.assertEqual(self.client.get("/incidents.csv").status_code, 403)


class RelationUserOperateurTests(TestCase):
    """Chaque User a au plus un profil Operateur (relation one-to-one)."""

    def test_un_seul_profil_par_user(self):
        u = User.objects.create_user("tech", password="motdepasse123")
        Operateur.objects.create(user=u, role="TECH", telephone="0600000000")
        self.assertEqual(u.operateur.role, "TECH")  # accès direct User -> Operateur
        with self.assertRaises(IntegrityError), transaction.atomic():
            Operateur.objects.create(user=u, role="MANAGER", telephone="0600000001")

    def test_suppression_user_supprime_profil(self):
        u = User.objects.create_user("tech", password="motdepasse123")
        Operateur.objects.create(user=u, role="TECH", telephone="0600000000")
        u.delete()
        self.assertFalse(Operateur.objects.exists())

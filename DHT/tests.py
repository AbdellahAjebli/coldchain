"""Tests de la partie C. Lancement : python manage.py test DHT"""
from unittest.mock import MagicMock, Mock, patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from .appel import alerter, notification_ntfy
from .models import Incident, Operateur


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
        with patch("DHT.appel.threading.Thread") as Thread:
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

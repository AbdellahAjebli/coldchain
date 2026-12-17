"""Tests de la partie C. Lancement : python manage.py test DHT"""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from .models import Dht11, Incident, Operateur


class ColdChainTests(TestCase):
    def setUp(self):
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


class GestionComptesTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", password="motdepasse123")
        u = User.objects.create_user("tech", password="motdepasse123")
        Operateur.objects.create(user=u, role="TECH", telephone="0600000000")

    def nouveau_compte(self, **modif):
        donnees = {"username": "manager", "first_name": "Sara", "last_name": "Alami",
                   "password": "Frigo-2026!", "role": "MANAGER",
                   "telephone": "0611111111", "is_active": "on"}
        donnees.update(modif)
        return self.client.post("/comptes/nouveau/", donnees)

    def test_non_admin_ne_peut_pas_gerer_les_comptes(self):
        self.client.login(username="tech", password="motdepasse123")
        self.assertEqual(self.client.get("/comptes/").status_code, 403)
        self.assertEqual(self.nouveau_compte().status_code, 403)
        self.assertFalse(User.objects.filter(username="manager").exists())
        # il ne peut pas non plus changer son propre rôle
        tech = User.objects.get(username="tech")
        r = self.client.post(f"/comptes/{tech.pk}/", {"username": "tech", "role": "CEO",
                                                      "telephone": "0600000000", "is_active": "on"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(tech.operateur.role, "TECH")

    def test_anonyme_redirige_vers_login(self):
        self.assertRedirects(self.client.get("/comptes/"), "/login/?next=/comptes/")

    def test_admin_cree_un_compte_avec_profil(self):
        self.client.login(username="admin", password="motdepasse123")
        self.assertRedirects(self.nouveau_compte(), "/comptes/")
        u = User.objects.get(username="manager")
        self.assertTrue(u.check_password("Frigo-2026!"))
        self.assertFalse(u.is_staff)
        self.assertEqual(u.operateur.role, "MANAGER")
        self.assertEqual(u.operateur.telephone, "0611111111")
        # Le nouveau compte peut se connecter et voir les incidents
        self.client.logout()
        self.assertTrue(self.client.login(username="manager", password="Frigo-2026!"))
        self.assertEqual(self.client.get("/incidents/").status_code, 200)

    def test_role_deja_pris(self):
        self.client.login(username="admin", password="motdepasse123")
        r = self.nouveau_compte(role="TECH")
        self.assertEqual(r.status_code, 200)  # formulaire réaffiché avec l'erreur
        self.assertContains(r, "déjà attribué")
        self.assertFalse(User.objects.filter(username="manager").exists())

    def test_admin_modifie_role_et_desactive(self):
        self.client.login(username="admin", password="motdepasse123")
        tech = User.objects.get(username="tech")
        r = self.client.post(f"/comptes/{tech.pk}/", {"username": "tech", "role": "CEO",
                                                      "telephone": "0622222222"})
        self.assertRedirects(r, "/comptes/")
        tech.refresh_from_db()
        self.assertEqual(tech.operateur.role, "CEO")
        self.assertFalse(tech.is_active)                    # case "actif" décochée
        self.assertTrue(tech.check_password("motdepasse123"))  # mot de passe inchangé

        # Un compte désactivé reçoit un message clair à la connexion
        self.client.logout()
        r = self.client.post("/login/", {"username": "tech", "password": "motdepasse123"})
        self.assertContains(r, "compte est désactivé")

    def test_bouton_activer_desactiver(self):
        self.client.login(username="admin", password="motdepasse123")
        tech = User.objects.get(username="tech")
        self.client.post(f"/comptes/{tech.pk}/activer/")
        tech.refresh_from_db()
        self.assertFalse(tech.is_active)
        self.client.post(f"/comptes/{tech.pk}/activer/")
        tech.refresh_from_db()
        self.assertTrue(tech.is_active)

    def test_ajout_profil_a_un_compte_sans_profil(self):
        u = User.objects.create_user("nouveau", password="motdepasse123")
        self.client.login(username="admin", password="motdepasse123")
        self.client.post(f"/comptes/{u.pk}/", {"username": "nouveau", "role": "CEO",
                                               "telephone": "0633333333", "is_active": "on"})
        self.assertEqual(Operateur.objects.get(user=u).role, "CEO")

    def test_message_sans_profil(self):
        User.objects.create_user("visiteur", password="motdepasse123")
        self.client.login(username="visiteur", password="motdepasse123")
        r = self.client.get("/incidents/")
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, "pas de profil Operateur", status_code=403)


class MesuresEspTests(TestCase):
    def setUp(self):
        User.objects.create_user("tech", password="motdepasse123")
        self.client.login(username="tech", password="motdepasse123")

    def test_aucune_mesure(self):
        d = self.client.get("/live/").json()
        self.assertEqual(d["etat"], "aucune")
        self.assertEqual(d["mesures"], [])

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

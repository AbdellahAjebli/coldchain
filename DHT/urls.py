from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .api import Dhtviews, Dlist
from .forms import ConnexionForm

urlpatterns = [
    # Pages
    path("", views.dashboard, name="dashboard"),
    path("latest/", views.latest_json, name="latest"),
    path("graph/temp/", views.graph_temp, name="graph_temp"),
    path("graph/hum/", views.graph_hum, name="graph_hum"),
    path("mesures.csv", views.export_mesures_csv, name="export_mesures"),
    path("incidents/", views.incidents, name="incidents"),
    path("incidents/<int:pk>/ack/", views.acquitter, name="ack"),
    path("incidents.csv", views.export_incidents_csv, name="export_incidents"),
    path("live/", views.live_json, name="live"),

    # Gestion des comptes (administrateur uniquement)
    path("comptes/", views.comptes, name="comptes"),
    path("comptes/nouveau/", views.creer_compte, name="creer_compte"),
    path("comptes/<int:pk>/", views.modifier_compte, name="modifier_compte"),
    path("comptes/<int:pk>/activer/", views.activer_compte, name="activer_compte"),

    # Connexion / déconnexion
    path("login/", auth_views.LoginView.as_view(template_name="login.html",
                                                    authentication_form=ConnexionForm), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),

    # API REST
    path("api", Dlist, name="dht-list"),
    path("api/post", Dhtviews.as_view(), name="dht-create"),
    # Anciennes routes gardées pour l'ESP8266 déjà programmé
    path("list/", Dlist),
    path("post/", Dhtviews.as_view()),
]

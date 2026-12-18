#!/usr/bin/env bash
# Déploie coldchain sur une VM Ubuntu neuve (ex. Azure, compte étudiant).
#
# Usage, depuis le dossier du projet cloné sur la VM :
#     bash deploy.sh
#
# Le script :
#   1. installe Docker et le plugin "docker compose" s'ils manquent ;
#   2. crée le fichier .env (clé secrète générée, IP publique dans ALLOWED_HOSTS) s'il n'existe pas ;
#   3. lance tout le projet avec  docker compose up -d --build.
# On peut le relancer sans risque (après un git pull par exemple) : .env et la base sont conservés.
set -euo pipefail

cd "$(dirname "$0")"

if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi

# --- 1. Docker -------------------------------------------------------------
if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
    echo "==> Installation de Docker"
    $SUDO apt-get update -y
    $SUDO apt-get install -y ca-certificates curl
    $SUDO install -m 0755 -d /etc/apt/keyrings
    $SUDO curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    $SUDO chmod a+r /etc/apt/keyrings/docker.asc
    . /etc/os-release
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${UBUNTU_CODENAME:-$VERSION_CODENAME} stable" \
        | $SUDO tee /etc/apt/sources.list.d/docker.list >/dev/null
    $SUDO apt-get update -y
    $SUDO apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    $SUDO systemctl enable --now docker
    # Permet d'utiliser "docker" sans sudo à la prochaine connexion SSH
    if [ -n "$SUDO" ]; then $SUDO usermod -aG docker "$USER" || true; fi
else
    echo "==> Docker déjà installé : $(docker --version)"
fi

# Tant que l'utilisateur n'est pas dans le groupe docker (nouvelle session SSH), passer par sudo
if docker info >/dev/null 2>&1; then DOCKER="docker"; else DOCKER="$SUDO docker"; fi

# --- 2. Fichier .env --------------------------------------------------------
est_une_ip() { [[ "$1" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; }

if [ ! -f .env ]; then
    echo "==> Création du fichier .env"
    # IP publique : d'abord le service de métadonnées Azure, sinon un service externe
    IP_PUBLIQUE="$(curl -sf -m 3 --noproxy '*' -H Metadata:true \
        'http://169.254.169.254/metadata/instance/network/interface/0/ipv4/ipAddress/0/publicIpAddress?api-version=2021-02-01&format=text' || true)"
    if ! est_une_ip "$IP_PUBLIQUE"; then
        IP_PUBLIQUE="$(curl -sf -m 5 https://api.ipify.org || true)"
    fi
    est_une_ip "$IP_PUBLIQUE" || IP_PUBLIQUE=""
    SECRET="$(openssl rand -hex 32 2>/dev/null || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"

    cp .env.example .env
    sed -i "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=${SECRET}|" .env
    if [ -n "$IP_PUBLIQUE" ]; then
        sed -i "s|^DJANGO_ALLOWED_HOSTS=.*|DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,${IP_PUBLIQUE}|" .env
        sed -i "s|^DJANGO_CSRF_TRUSTED_ORIGINS=.*|DJANGO_CSRF_TRUSTED_ORIGINS=http://localhost,http://${IP_PUBLIQUE}|" .env
    else
        echo "!! IP publique introuvable : ajoutez-la à la main dans DJANGO_ALLOWED_HOSTS (.env)"
    fi
else
    echo "==> .env déjà présent : conservé"
    IP_PUBLIQUE="$(grep -oE '[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+' <<<"$(grep ^DJANGO_ALLOWED_HOSTS= .env)" | grep -v '^127\.' | tail -n1 || true)"
fi

# --- 3. Lancement -----------------------------------------------------------
echo "==> Construction et lancement des conteneurs"
$DOCKER compose up -d --build
$DOCKER compose ps

IP_AFFICHEE="${IP_PUBLIQUE:-<IP_PUBLIQUE_DE_LA_VM>}"
cat <<EOF

Projet lancé.
  Site web      : http://${IP_AFFICHEE}/
  Broker MQTT   : ${IP_AFFICHEE}:1883  (à mettre dans le code de l'ESP)

Créer le CEO (une seule fois) :
  ${DOCKER} compose exec web python manage.py creer_ceo

Sur Azure, ouvrir les ports entrants 22, 80 et 1883 (groupe de sécurité réseau de la VM).
EOF

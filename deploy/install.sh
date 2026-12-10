#!/usr/bin/env bash
# Installe ou met à jour la stack Docker de production de Demande Dev.
# Idempotent : peut être relancé après avoir complété deploy/.env.
set -euo pipefail

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$DEPLOY_DIR/.." && pwd)"
COMPOSE_FILE="$DEPLOY_DIR/docker-compose.prod.yml"
ENV_FILE="$DEPLOY_DIR/.env"
EXAMPLE_FILE="$DEPLOY_DIR/.env.production.example"

cd "$ROOT_DIR"

info() { printf '[info] %s\n' "$*"; }
warn() { printf '[warn] %s\n' "$*" >&2; }
fail() { printf '[error] %s\n' "$*" >&2; exit 1; }

if [ "$(id -u)" -ne 0 ]; then
  fail "Exécutez avec sudo : sudo ./deploy/install.sh"
fi

[ -f "$COMPOSE_FILE" ] || fail "Fichier introuvable : $COMPOSE_FILE"
[ -f "$EXAMPLE_FILE" ] || fail "Fichier introuvable : $EXAMPLE_FILE"
[ -f "$ROOT_DIR/Dockerfile" ] || fail "Dockerfile introuvable dans $ROOT_DIR"

APT_LOCK_TIMEOUT=120
apt_install() {
  DEBIAN_FRONTEND=noninteractive apt-get -o "DPkg::Lock::Timeout=$APT_LOCK_TIMEOUT" install -y "$@"
}

# --- Docker et outils système ------------------------------------------------
if ! command -v docker >/dev/null 2>&1; then
  info "Installation de Docker et des outils système..."
  apt-get -o "DPkg::Lock::Timeout=$APT_LOCK_TIMEOUT" update
  apt_install docker.io curl openssl python3 unzip ca-certificates \
    || fail "Installation de Docker impossible. Vérifiez le dépôt 'universe' et l'accès réseau."
fi

for tool in curl openssl python3 unzip; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    apt-get -o "DPkg::Lock::Timeout=$APT_LOCK_TIMEOUT" update
    apt_install "$tool" || fail "Impossible d'installer $tool."
  fi
done
if [ ! -e /etc/ssl/certs/ca-certificates.crt ]; then
  apt-get -o "DPkg::Lock::Timeout=$APT_LOCK_TIMEOUT" update
  apt_install ca-certificates || fail "Impossible d'installer ca-certificates."
fi

if ! docker compose version >/dev/null 2>&1; then
  info "Installation du plugin Docker Compose..."
  apt-get -o "DPkg::Lock::Timeout=$APT_LOCK_TIMEOUT" update
  if ! apt_install docker-compose-v2; then
    warn "Le paquet docker-compose-v2 n'est pas disponible ; téléchargement du plugin officiel..."
    case "$(uname -m)" in
      x86_64|aarch64) COMPOSE_ARCH="$(uname -m)" ;;
      *) fail "Architecture $(uname -m) non prise en charge pour le téléchargement de Docker Compose." ;;
    esac
    install -d /usr/local/lib/docker/cli-plugins
    curl -fsSL --retry 3 --connect-timeout 15 \
      "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-$COMPOSE_ARCH" \
      -o /usr/local/lib/docker/cli-plugins/docker-compose \
      || fail "Téléchargement de Docker Compose impossible. Vérifiez l'accès à GitHub ou installez le plugin manuellement."
    chmod 755 /usr/local/lib/docker/cli-plugins/docker-compose
  fi
  docker compose version >/dev/null 2>&1 \
    || fail "Docker Compose est toujours introuvable. Si Docker vient de snap, installez Docker CE ou le plugin Compose manuellement."
fi

if command -v systemctl >/dev/null 2>&1; then
  systemctl enable docker >/dev/null 2>&1 || true
fi
if ! docker info >/dev/null 2>&1; then
  info "Démarrage du service Docker..."
  if command -v systemctl >/dev/null 2>&1; then
    systemctl start docker >/dev/null 2>&1 || true
  fi
fi
DOCKER_READY=0
for _ in $(seq 1 15); do
  if docker info >/dev/null 2>&1; then
    DOCKER_READY=1
    break
  fi
  sleep 2
done
[ "$DOCKER_READY" -eq 1 ] \
  || fail "Le démon Docker n'est pas accessible. Essayez : sudo systemctl enable --now docker"

# --- Configuration -----------------------------------------------------------
ENV_CREATED=0
if [ ! -f "$ENV_FILE" ]; then
  LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
  if command -v ip >/dev/null 2>&1; then
    ROUTE_IP="$(ip route get 1.1.1.1 2>/dev/null | awk '{print $7; exit}')"
    [ -n "${ROUTE_IP:-}" ] && LAN_IP="$ROUTE_IP"
  fi
  [ -n "$LAN_IP" ] || fail "Impossible de détecter l'adresse IP. Créez deploy/.env depuis deploy/.env.production.example."
  if [[ "$LAN_IP" == *:* ]]; then
    DEFAULT_SITE_URL="https://[$LAN_IP]"
  else
    DEFAULT_SITE_URL="https://$LAN_IP"
  fi
  SECRET_KEY="$(openssl rand -hex 32)"
  POSTGRES_PASSWORD="$(openssl rand -hex 24)"
  SITE_ADDRESS="${SITE_ADDRESS:-$DEFAULT_SITE_URL}"

  info "Création de deploy/.env (URL : $SITE_ADDRESS)..."
  python3 - "$EXAMPLE_FILE" "$ENV_FILE" "$SECRET_KEY" "$POSTGRES_PASSWORD" "$SITE_ADDRESS" <<'PY'
import sys
from pathlib import Path

example, target, secret, password, site = sys.argv[1:]
text = Path(example).read_text()
text = text.replace("SECRET_KEY=CHANGE_ME", f"SECRET_KEY={secret}")
text = text.replace("POSTGRES_PASSWORD=CHANGE_ME", f"POSTGRES_PASSWORD={password}")
text = text.replace(
    "postgresql+psycopg://demande_dev:CHANGE_ME@db:5432/demande_dev",
    f"postgresql+psycopg://demande_dev:{password}@db:5432/demande_dev",
)
text = text.replace("APP_BASE_URL=https://CHANGE_ME", f"APP_BASE_URL={site}")
text = text.replace("SITE_ADDRESS=https://CHANGE_ME", f"SITE_ADDRESS={site}")
Path(target).write_text(text)
PY
  chmod 600 "$ENV_FILE"
  ENV_CREATED=1
fi

chmod 600 "$ENV_FILE"

mkdir -p "$DEPLOY_DIR/data/livrables" "$DEPLOY_DIR/data/backups" "$DEPLOY_DIR/data/tls"
chown -R 1000:1000 "$DEPLOY_DIR/data/livrables" "$DEPLOY_DIR/data/backups"
chmod 750 "$DEPLOY_DIR/data/livrables"
chmod 700 "$DEPLOY_DIR/data/backups"
chmod 755 "$DEPLOY_DIR/data/tls"

env_value() {
  local value
  value="$(grep -E "^$1=" "$ENV_FILE" 2>/dev/null | tail -n 1 | cut -d= -f2- || true)"
  value="${value%$'\r'}"
  value="${value#\"}"
  value="${value%\"}"
  value="${value#\'}"
  value="${value%\'}"
  printf '%s' "$value"
}

if grep -q 'CHANGE_ME' "$ENV_FILE"; then
  fail "deploy/.env contient encore CHANGE_ME (lignes : $(grep -n 'CHANGE_ME' "$ENV_FILE" | cut -d: -f1 | tr '\n' ' '))."
fi

SITE_ADDRESS="$(env_value SITE_ADDRESS)"
APP_BASE_URL="$(env_value APP_BASE_URL)"
[ -n "$SITE_ADDRESS" ] || fail "SITE_ADDRESS est vide dans deploy/.env."
[ -n "$APP_BASE_URL" ] || fail "APP_BASE_URL est vide dans deploy/.env."
case "$SITE_ADDRESS" in
  http://*|https://*) ;;
  *) fail "SITE_ADDRESS doit commencer par http:// ou https://." ;;
esac
case "$APP_BASE_URL" in
  http://*|https://*) ;;
  *) fail "APP_BASE_URL doit commencer par http:// ou https://." ;;
esac
if [ "${SITE_ADDRESS%/}" != "${APP_BASE_URL%/}" ]; then
  warn "SITE_ADDRESS et APP_BASE_URL sont différents. Le certificat et l'URL applicative peuvent ne pas correspondre."
fi

AD_AUTH_ENABLED="$(env_value AD_AUTH_ENABLED)"
if [ "$AD_AUTH_ENABLED" = "1" ]; then
  missing=()
  for variable in AD_SERVER AD_BASE_DN AD_ADMIN_GROUP_DN AD_DEVELOPER_GROUP_DN; do
    [ -n "$(env_value "$variable")" ] || missing+=("$variable")
  done

  if [ "${#missing[@]}" -gt 0 ]; then
    if [ "$ENV_CREATED" -eq 1 ]; then
      printf '\nConfiguration créée : %s\n' "$ENV_FILE"
    else
      printf '\nConfiguration incomplète : %s\n' "$ENV_FILE"
    fi
    printf 'Il reste à renseigner :\n'
    printf '  - %s\n' "${missing[@]}"
    cat <<EOF

Puis copiez le certificat CA LDAPS (si AD utilise une PKI interne) :
  sudo cp /chemin/vers/root-ca.pem $DEPLOY_DIR/data/tls/
  sudo chmod 644 $DEPLOY_DIR/data/tls/root-ca.pem
et renseignez dans deploy/.env :
  AD_CA_CERT_FILE=/app/instance/tls/root-ca.pem

Relancez ensuite :
  sudo ./deploy/install.sh

EOF
    if [ "$ENV_CREATED" -eq 1 ]; then
      exit 0
    fi
    exit 1
  fi

  AD_CA_CERT_FILE="$(env_value AD_CA_CERT_FILE)"
  if [ -n "$AD_CA_CERT_FILE" ]; then
    case "$AD_CA_CERT_FILE" in
      /app/instance/tls/*) ;;
      *) fail "AD_CA_CERT_FILE doit être un chemin DANS le conteneur (ex. /app/instance/tls/root-ca.pem). Valeur actuelle : $AD_CA_CERT_FILE" ;;
    esac
    CA_RELATIVE="${AD_CA_CERT_FILE#/app/instance/tls/}"
    HOST_CA_FILE="$DEPLOY_DIR/data/tls/$CA_RELATIVE"
    if [ ! -r "$HOST_CA_FILE" ]; then
      fail "Certificat AD introuvable : $HOST_CA_FILE
Copiez-le puis relancez :
  sudo cp /chemin/vers/root-ca.pem '$HOST_CA_FILE'
  sudo chmod 644 '$HOST_CA_FILE'"
    fi
    if command -v openssl >/dev/null 2>&1 \
      && ! openssl x509 -in "$HOST_CA_FILE" -noout >/dev/null 2>&1; then
      fail "Le fichier CA n'est pas un certificat PEM lisible : $HOST_CA_FILE"
    fi
    chmod 644 "$HOST_CA_FILE" 2>/dev/null || true
    info "CA AD : $HOST_CA_FILE -> $AD_CA_CERT_FILE"
  fi

  AD_SERVER="$(env_value AD_SERVER)"
  AD_PORT="$(env_value AD_PORT)"
  AD_PORT="${AD_PORT:-636}"
  if ! getent hosts "$AD_SERVER" >/dev/null 2>&1; then
    warn "Le serveur ne résout pas $AD_SERVER. Le conteneur ne pourra pas joindre Active Directory."
  elif command -v timeout >/dev/null 2>&1; then
    if ! timeout 5 bash -c "</dev/tcp/$AD_SERVER/$AD_PORT" 2>/dev/null; then
      warn "Connexion TCP vers $AD_SERVER:$AD_PORT impossible depuis l'hôte. Vérifiez le firewall."
    fi
  fi
else
  warn "AD_AUTH_ENABLED n'est pas 1. En production, la connexion renverra 503 : activez Active Directory."
fi

# --- Pré-vol ----------------------------------------------------------------
if command -v ss >/dev/null 2>&1; then
  busy=""
  for port in 80 443; do
    if ss -H -ltn "sport = :$port" 2>/dev/null | grep -q .; then
      busy="$busy $port"
    fi
  done
  if [ -n "$busy" ]; then
    if ! docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" \
      ps --services --filter status=running 2>/dev/null | grep -qx caddy; then
      printf '\nPort(s) déjà utilisé(s) :%s\n' "$busy" >&2
      ss -ltnp 2>/dev/null | grep -E ':(80|443)\b' >&2 || true
      fail "Caddy a besoin des ports 80 et 443. Arrêtez le service qui les occupe (souvent nginx ou apache) puis relancez :
  sudo systemctl disable --now nginx
  sudo systemctl disable --now apache2
Ou adaptez deploy/docker-compose.prod.yml et deploy/Caddyfile si un reverse proxy doit rester devant l'application."
    fi
  fi
fi

if ! docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" config -q; then
  fail "Configuration Docker Compose invalide. Vérifiez deploy/.env (valeurs avec \$ ou # à mettre entre guillemets)."
fi

health_check() {
  local url="$1"
  curl -ksSf --max-time 5 --output /dev/null "$url" 2>/dev/null && return 0
  local scheme authority host port
  scheme="${url%%://*}"
  authority="${url#*://}"
  authority="${authority%%/*}"
  host="${authority%%:*}"
  if [ "$scheme" = "https" ]; then
    port=443
  else
    port=80
  fi
  curl -ksSf --max-time 5 --resolve "$host:$port:127.0.0.1" --output /dev/null "$url" 2>/dev/null
}

# --- Construction et démarrage ----------------------------------------------
info "Construction de l'image Docker demande-dev:latest..."
if ! docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" build; then
  cat >&2 <<EOF
[error] La construction de l'image a échoué.
Vérifiez :
  - l'accès Internet (Docker Hub, PyPI) et un éventuel proxy ;
  - l'espace disque : df -h / ;
  - que 'deploy' est présent dans .dockerignore ;
  - la sortie ci-dessus.
Puis relancez : sudo ./deploy/install.sh
EOF
  exit 1
fi

info "Démarrage de la stack..."
if ! docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --no-build; then
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps || true
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" logs --tail=100 db app caddy || true
  fail "Le démarrage des conteneurs a échoué."
fi

SITE_URL="${APP_BASE_URL%/}"
info "Attente de $SITE_URL/health..."
READY=0
for _ in $(seq 1 90); do
  if health_check "$SITE_URL/health"; then
    READY=1
    break
  fi
  sleep 2
done

if [ "$READY" -ne 1 ]; then
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps || true
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" logs --tail=120 db app caddy || true
  fail "L'application ne répond pas sur $SITE_URL. Lancez : sudo ./deploy/doctor.sh"
fi

if [ "$AD_AUTH_ENABLED" = "1" ] && [ -n "${AD_SERVER:-}" ]; then
  AD_PORT="$(env_value AD_PORT)"
  AD_PORT="${AD_PORT:-636}"
  if docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T app \
    python -c 'import socket, sys; socket.create_connection((sys.argv[1], int(sys.argv[2])), 5).close()' \
    "$AD_SERVER" "$AD_PORT" >/dev/null 2>&1; then
    info "Active Directory joignable depuis le conteneur ($AD_SERVER:$AD_PORT)."
  else
    warn "Le conteneur ne joint pas $AD_SERVER:$AD_PORT. La connexion AD renverra 503 : vérifiez le DNS Docker et le firewall."
  fi
fi

if ! docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T caddy \
  cat /data/caddy/pki/authorities/local/root.crt > "$DEPLOY_DIR/caddy-root.crt" 2>/dev/null; then
  warn "Impossible d'exporter le certificat Caddy. Utilisez 'docker compose ... exec -T caddy cat ...'."
fi
chmod 644 "$DEPLOY_DIR/caddy-root.crt" 2>/dev/null || true

# --- Sauvegarde quotidienne -------------------------------------------------
if command -v systemctl >/dev/null 2>&1; then
  if ! dpkg -s cron >/dev/null 2>&1; then
    apt-get -o "DPkg::Lock::Timeout=$APT_LOCK_TIMEOUT" update >/dev/null 2>&1 || true
    DEBIAN_FRONTEND=noninteractive apt-get -o "DPkg::Lock::Timeout=$APT_LOCK_TIMEOUT" install -y cron >/dev/null 2>&1 \
      || warn "Le paquet cron n'a pas pu être installé : la sauvegarde automatique ne tournera pas."
  fi
  systemctl enable --now cron >/dev/null 2>&1 \
    || warn "Le service cron n'a pas pu être démarré : la sauvegarde automatique ne tournera pas."
fi

cat > /etc/cron.d/demande-dev-backup <<EOF
SHELL=/bin/sh
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
30 2 * * * root cd $ROOT_DIR && docker compose --env-file $ENV_FILE -f $COMPOSE_FILE exec -T app flask --app run.py sauvegarde >> /var/log/demande-dev-backup.log 2>&1
EOF
chmod 644 /etc/cron.d/demande-dev-backup
touch /var/log/demande-dev-backup.log
chmod 600 /var/log/demande-dev-backup.log

cat <<EOF

Déploiement terminé.
URL                      : $SITE_URL
Certificat Caddy         : $DEPLOY_DIR/caddy-root.crt
Sauvegarde quotidienne   : 02:30 (rétention 14 jours)
Diagnostic               : sudo ./deploy/doctor.sh
Mise à jour              : git pull && sudo ./deploy/install.sh

Commandes utiles :
  sudo docker compose --env-file $ENV_FILE -f $COMPOSE_FILE ps
  sudo docker compose --env-file $ENV_FILE -f $COMPOSE_FILE logs -f app caddy
  sudo tail -n 100 /var/log/demande-dev-backup.log

EOF
if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q 'Status: active'; then
  echo "UFW est actif : vérifiez que les ports 80 et 443 sont autorisés."
fi

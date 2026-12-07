#!/usr/bin/env bash
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Exécutez avec sudo : sudo ./deploy/install.sh" >&2
  exit 1
fi

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$DEPLOY_DIR/.." && pwd)"
COMPOSE_FILE="$DEPLOY_DIR/docker-compose.prod.yml"
ENV_FILE="$DEPLOY_DIR/.env"

if ! command -v docker >/dev/null 2>&1; then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y \
    docker.io docker-compose-v2 curl openssl python3 unzip
  systemctl enable --now docker
fi

if ! docker compose version >/dev/null 2>&1; then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y docker-compose-v2
fi

if [ ! -f "$ENV_FILE" ]; then
  LAN_IP="$(hostname -I | awk '{print $1}')"
  if [ -z "$LAN_IP" ]; then
    echo "Impossible de détecter l'adresse IP du serveur." >&2
    exit 1
  fi
  SECRET_KEY="$(openssl rand -hex 32)"
  POSTGRES_PASSWORD="$(openssl rand -hex 24)"
  SITE_ADDRESS="https://$LAN_IP"

  python3 - "$DEPLOY_DIR/.env.production.example" "$ENV_FILE" \
    "$SECRET_KEY" "$POSTGRES_PASSWORD" "$SITE_ADDRESS" <<'PY'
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
  echo "Configuration générée pour $SITE_ADDRESS"
else
  echo "Configuration existante conservée : $ENV_FILE"
fi

chmod 600 "$ENV_FILE"

if grep -q 'CHANGE_ME' "$ENV_FILE"; then
  echo "Le fichier $ENV_FILE contient encore CHANGE_ME." >&2
  exit 1
fi

env_value() {
  grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | sed -e 's/^["'\'']//' -e 's/["'\'']$//'
}

if [ "$(env_value AD_AUTH_ENABLED)" = "1" ]; then
  for variable in AD_SERVER AD_BASE_DN AD_ADMIN_GROUP_DN AD_DEVELOPER_GROUP_DN; do
    if [ -z "$(env_value "$variable")" ]; then
      echo "AD_AUTH_ENABLED=1 mais $variable est vide dans $ENV_FILE." >&2
      exit 1
    fi
  done
  CA_FILE="$(env_value AD_CA_CERT_FILE)"
  if [ -n "$CA_FILE" ]; then
    HOST_CA_FILE="$DEPLOY_DIR/data/tls/$(basename "$CA_FILE")"
    if [ ! -r "$HOST_CA_FILE" ]; then
      echo "Certificat AD introuvable : $HOST_CA_FILE" >&2
      exit 1
    fi
  fi
else
  echo "AVERTISSEMENT : AD_AUTH_ENABLED n'est pas 1. La production n'accepte" >&2
  echo "que l'authentification Active Directory : la page de connexion renverra 503." >&2
fi

mkdir -p "$DEPLOY_DIR/data/livrables" "$DEPLOY_DIR/data/backups" \
  "$DEPLOY_DIR/data/tls"
chown -R 1000:1000 "$DEPLOY_DIR/data/livrables" "$DEPLOY_DIR/data/backups"
chmod 750 "$DEPLOY_DIR/data/livrables"
chmod 700 "$DEPLOY_DIR/data/backups"
chmod 755 "$DEPLOY_DIR/data/tls"

docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --build

SITE_URL="$(env_value APP_BASE_URL)"
SITE_URL="${SITE_URL%/}"

READY=0
for _ in $(seq 1 60); do
  if curl -ksSf --max-time 5 "$SITE_URL/health" >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 2
done

if [ "$READY" -ne 1 ]; then
  echo "L'application ne répond pas sur $SITE_URL." >&2
  echo "Consultez les journaux :" >&2
  echo "  docker compose --env-file $ENV_FILE -f $COMPOSE_FILE logs --tail=100" >&2
  exit 1
fi

docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T caddy \
  cat /data/caddy/pki/authorities/local/root.crt > "$DEPLOY_DIR/caddy-root.crt" || true
chmod 644 "$DEPLOY_DIR/caddy-root.crt" 2>/dev/null || true

cat > /etc/cron.d/demande-dev-backup <<EOF
SHELL=/bin/sh
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
30 2 * * * root cd $ROOT_DIR && docker compose --env-file $ENV_FILE -f $COMPOSE_FILE exec -T app flask --app run.py sauvegarde >> /var/log/demande-dev-backup.log 2>&1
EOF
chmod 644 /etc/cron.d/demande-dev-backup
touch /var/log/demande-dev-backup.log
chmod 600 /var/log/demande-dev-backup.log

echo
echo "Déploiement terminé."
echo "URL : $SITE_URL"
echo "Certificat interne : $DEPLOY_DIR/caddy-root.crt"
echo "Sauvegarde quotidienne : 02:30, rétention 14 jours"
echo
echo "Commandes utiles :"
echo "  docker compose --env-file $ENV_FILE -f $COMPOSE_FILE ps"
echo "  docker compose --env-file $ENV_FILE -f $COMPOSE_FILE logs -f app caddy"
echo "  tail -n 100 /var/log/demande-dev-backup.log"
echo
if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q 'Status: active'; then
  echo "UFW est actif : vérifiez que les ports 80 et 443 sont autorisés."
fi

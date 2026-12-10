#!/usr/bin/env bash
# Restaure une sauvegarde PostgreSQL + livrables dans la stack de production.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Exécutez avec sudo : sudo ./deploy/restore-backup.sh /chemin/vers/sauvegarde.zip" >&2
  exit 1
fi

if [ "$#" -ne 1 ]; then
  echo "Usage : sudo ./deploy/restore-backup.sh /chemin/vers/sauvegarde.zip" >&2
  exit 1
fi

ARCHIVE="$1"
DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$DEPLOY_DIR/.." && pwd)"
COMPOSE_FILE="$DEPLOY_DIR/docker-compose.prod.yml"
ENV_FILE="$DEPLOY_DIR/.env"

cd "$ROOT_DIR"

[ -f "$ARCHIVE" ] || { echo "Archive introuvable : $ARCHIVE" >&2; exit 1; }
[ -f "$ENV_FILE" ] || { echo "Configuration introuvable : $ENV_FILE (lancez install.sh)." >&2; exit 1; }

if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
  echo "Le démon Docker n'est pas accessible. Lancez : sudo systemctl enable --now docker" >&2
  exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
  echo "Docker Compose est absent. Lancez : sudo ./deploy/install.sh" >&2
  exit 1
fi

if ! command -v unzip >/dev/null 2>&1; then
  APT_LOCK_TIMEOUT=120
  apt-get -o "DPkg::Lock::Timeout=$APT_LOCK_TIMEOUT" update
  DEBIAN_FRONTEND=noninteractive apt-get -o "DPkg::Lock::Timeout=$APT_LOCK_TIMEOUT" install -y unzip \
    || { echo "Impossible d'installer unzip." >&2; exit 1; }
fi

SITE_URL="$(grep -E '^APP_BASE_URL=' "$ENV_FILE" | tail -n 1 | cut -d= -f2- \
  | sed -e 's/^["'\'']//' -e 's/["'\'']$//')"
SITE_URL="${SITE_URL%/}"
if [ -z "$SITE_URL" ]; then
  echo "APP_BASE_URL est absent de $ENV_FILE." >&2
  exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

unzip -q "$ARCHIVE" -d "$TMP_DIR"
# Le conteneur app tourne avec l'UID 1000 : le dossier temporaire root doit
# rester traversable, et les livrables lisibles.
chmod 755 "$TMP_DIR"
if [ -d "$TMP_DIR/livrables" ]; then
  chmod -R a+rX "$TMP_DIR/livrables"
fi

if [ ! -f "$TMP_DIR/demande_dev.dump" ]; then
  if [ -f "$TMP_DIR/demande_dev.db" ]; then
    cat >&2 <<'EOF'
Cette sauvegarde contient une base SQLite (demande_dev.db), pas un dump
PostgreSQL (demande_dev.dump). La restauration automatique vers PostgreSQL
n'est pas prise en charge : la sauvegarde doit être créée depuis une instance
PostgreSQL (DATABASE_URL=postgresql+psycopg://...).
EOF
  else
    echo "Le fichier demande_dev.dump est absent de l'archive." >&2
  fi
  exit 1
fi

echo "Cette opération remplace la base PostgreSQL et les livrables du serveur."
read -r -p "Continuer ? [oui/N] " REPONSE
case "$REPONSE" in
  oui|OUI|o|O) ;;
  *) echo "Annulé."; exit 1 ;;
esac

echo "Démarrage de PostgreSQL..."
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d db

DB_READY=0
for _ in $(seq 1 30); do
  if docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
    sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"' >/dev/null 2>&1; then
    DB_READY=1
    break
  fi
  sleep 2
done
if [ "$DB_READY" -ne 1 ]; then
  echo "PostgreSQL n'est pas prêt." >&2
  exit 1
fi

echo "Arrêt de l'application et de Caddy..."
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" stop app caddy || true

echo "Restauration de la base..."
if ! docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
  sh -c 'pg_restore --clean --if-exists --single-transaction --no-owner --no-privileges \
  -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$TMP_DIR/demande_dev.dump"; then
  echo "La restauration a échoué ; la transaction a été annulée." >&2
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --no-build || true
  exit 1
fi

if [ -d "$TMP_DIR/livrables" ]; then
  echo "Restauration des livrables..."
  if ! docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" run --rm --no-deps \
    -v "$TMP_DIR/livrables:/restore:ro" --entrypoint sh app -c \
    'mkdir -p /app/instance/livrables && cp -a /restore/. /app/instance/livrables/'; then
    echo "La copie des livrables a échoué." >&2
    docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --no-build || true
    exit 1
  fi
fi

echo "Redémarrage de la stack..."
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --no-build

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

for _ in $(seq 1 60); do
  if health_check "$SITE_URL/health"; then
    echo "Restauration terminée. Application disponible sur $SITE_URL"
    exit 0
  fi
  sleep 2
done

echo "Restauration effectuée, mais l'application ne répond pas encore." >&2
echo "Diagnostic : sudo ./deploy/doctor.sh" >&2
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" logs --tail=100 app caddy >&2 || true
exit 1

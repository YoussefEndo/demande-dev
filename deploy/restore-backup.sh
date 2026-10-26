#!/usr/bin/env bash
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
COMPOSE_FILE="$DEPLOY_DIR/docker-compose.prod.yml"
ENV_FILE="$DEPLOY_DIR/.env"

if [ ! -f "$ARCHIVE" ]; then
  echo "Archive introuvable : $ARCHIVE" >&2
  exit 1
fi
if [ ! -f "$ENV_FILE" ]; then
  echo "Configuration introuvable : $ENV_FILE" >&2
  exit 1
fi

set -a
. "$ENV_FILE"
set +a

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT
unzip -q "$ARCHIVE" -d "$TMP_DIR"

if [ ! -f "$TMP_DIR/demande_dev.dump" ]; then
  echo "Le fichier demande_dev.dump est absent de l'archive." >&2
  exit 1
fi

echo "Cette opération remplace la base PostgreSQL et les livrables du serveur."
read -r -p "Continuer ? [oui/N] " REPONSE
case "$REPONSE" in
  oui|OUI|o|O) ;;
  *) echo "Annulé."; exit 1 ;;
esac

docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" stop app caddy
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
  pg_restore --clean --if-exists --no-owner --no-privileges \
  -U "$POSTGRES_USER" -d "$POSTGRES_DB" < "$TMP_DIR/demande_dev.dump"

if [ -d "$TMP_DIR/livrables" ]; then
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" run --rm --no-deps \
    -v "$TMP_DIR/livrables:/restore:ro" --entrypoint sh app -c \
    'mkdir -p /app/instance/livrables && cp -a /restore/. /app/instance/livrables/'
fi

docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d

SITE_URL="${APP_BASE_URL%/}"
for _ in $(seq 1 60); do
  if curl -ksSf --max-time 5 "$SITE_URL/health" >/dev/null 2>&1; then
    echo "Restauration terminée. Application disponible sur $SITE_URL"
    exit 0
  fi
  sleep 2
done

echo "Restauration effectuée, mais l'application ne répond pas encore." >&2
echo "Consultez : docker compose --env-file $ENV_FILE -f $COMPOSE_FILE logs --tail=100" >&2
exit 1

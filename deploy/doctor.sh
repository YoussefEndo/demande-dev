#!/usr/bin/env bash
# Diagnostic en lecture seule du déploiement Demande Dev.
# Usage : sudo ./deploy/doctor.sh
set -uo pipefail

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$DEPLOY_DIR/.." && pwd)"
COMPOSE_FILE="$DEPLOY_DIR/docker-compose.prod.yml"
ENV_FILE="$DEPLOY_DIR/.env"

cd "$ROOT_DIR"

FAILURES=0
WARNINGS=0
ok() { printf '[ OK ] %s\n' "$*"; }
warn() { printf '[WARN] %s\n' "$*"; WARNINGS=$((WARNINGS + 1)); }
fail() { printf '[FAIL] %s\n' "$*"; FAILURES=$((FAILURES + 1)); }
section() { printf '\n== %s ==\n' "$*"; }

if [ "$(id -u)" -ne 0 ] && [ -f "$ENV_FILE" ] && [ ! -r "$ENV_FILE" ]; then
  echo "Le fichier $ENV_FILE est protégé. Relancez avec : sudo ./deploy/doctor.sh" >&2
  exit 2
fi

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

section "Système"
if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  ok "${PRETTY_NAME:-Linux} / $(uname -m)"
else
  warn "Impossible de lire /etc/os-release."
fi

AVAILABLE_KB="$(df -Pk "$ROOT_DIR" 2>/dev/null | awk 'NR==2 {print $4}')"
if [ -n "$AVAILABLE_KB" ] && [ "$AVAILABLE_KB" -lt 2097152 ]; then
  warn "Moins de 2 Go libres sur le disque : $(df -h "$ROOT_DIR" | awk 'NR==2 {print $4}') disponible."
else
  ok "Espace disque : $(df -h "$ROOT_DIR" 2>/dev/null | awk 'NR==2 {print $4}') disponible."
fi

section "Docker"
if ! command -v docker >/dev/null 2>&1; then
  fail "Docker est absent. Lancez : sudo ./deploy/install.sh"
elif ! docker info >/dev/null 2>&1; then
  fail "Le démon Docker n'est pas accessible. Essayez : sudo systemctl enable --now docker"
else
  ok "$(docker --version)"
  ok "Démon Docker accessible."
fi

if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  ok "$(docker compose version)"
else
  fail "Le plugin Docker Compose est absent. Lancez : sudo ./deploy/install.sh"
fi

section "Contexte de build"
if [ -f "$ROOT_DIR/.dockerignore" ] && grep -qxF 'deploy' "$ROOT_DIR/.dockerignore"; then
  ok "'deploy' est exclu du contexte de build (pas de secrets dans l'image)."
else
  fail "Ajoutez 'deploy' à .dockerignore : sinon secrets, CA et sauvegardes entrent dans l'image."
fi

section "Configuration"
if [ ! -f "$ENV_FILE" ]; then
  fail "$ENV_FILE est absent. Lancez : sudo ./deploy/install.sh"
else
  ok "$ENV_FILE présent."
  MODE="$(stat -c '%a' "$ENV_FILE" 2>/dev/null || true)"
  if [ "$MODE" = "600" ]; then
    ok "Permissions du fichier : 600."
  else
    warn "Permissions de $ENV_FILE : ${MODE:-inconnues} (attendu : 600)."
  fi

  if grep -q 'CHANGE_ME' "$ENV_FILE"; then
    fail "deploy/.env contient encore CHANGE_ME."
  else
    ok "Aucun CHANGE_ME restant."
  fi

  SITE_ADDRESS="$(env_value SITE_ADDRESS)"
  APP_BASE_URL="$(env_value APP_BASE_URL)"
  [ -n "$SITE_ADDRESS" ] && ok "SITE_ADDRESS : $SITE_ADDRESS" || fail "SITE_ADDRESS est vide."
  [ -n "$APP_BASE_URL" ] && ok "APP_BASE_URL : $APP_BASE_URL" || fail "APP_BASE_URL est vide."

  AD_AUTH_ENABLED="$(env_value AD_AUTH_ENABLED)"
  if [ "$AD_AUTH_ENABLED" = "1" ]; then
    ok "AD_AUTH_ENABLED=1."
    missing=""
    for variable in AD_SERVER AD_BASE_DN AD_ADMIN_GROUP_DN AD_DEVELOPER_GROUP_DN; do
      [ -n "$(env_value "$variable")" ] || missing="$missing $variable"
    done
    if [ -n "$missing" ]; then
      fail "Variables AD manquantes :$missing"
    else
      ok "Variables AD obligatoires présentes."
    fi

    AD_CA_CERT_FILE="$(env_value AD_CA_CERT_FILE)"
    if [ -n "$AD_CA_CERT_FILE" ]; then
      case "$AD_CA_CERT_FILE" in
        /app/instance/tls/*) ok "AD_CA_CERT_FILE pointe dans le conteneur : $AD_CA_CERT_FILE." ;;
        *) fail "AD_CA_CERT_FILE doit commencer par /app/instance/tls/ (valeur : $AD_CA_CERT_FILE)." ;;
      esac
      CA_RELATIVE="${AD_CA_CERT_FILE#/app/instance/tls/}"
      HOST_CA_FILE="$DEPLOY_DIR/data/tls/$CA_RELATIVE"
      if [ -r "$HOST_CA_FILE" ]; then
        ok "CA présent : $HOST_CA_FILE."
        if command -v openssl >/dev/null 2>&1 && openssl x509 -in "$HOST_CA_FILE" -noout >/dev/null 2>&1; then
          ok "CA au format PEM valide."
        else
          fail "CA illisible ou au mauvais format : $HOST_CA_FILE."
        fi
      else
        fail "CA introuvable : $HOST_CA_FILE."
      fi
    else
      warn "AD_CA_CERT_FILE est vide : un CA public est supposé."
    fi
  else
    warn "AD_AUTH_ENABLED n'est pas 1 : la connexion renverra 503 en production."
  fi
fi

section "Réseau et ports"
if command -v ss >/dev/null 2>&1; then
  CADDY_RUNNING=0
  if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
    if docker ps --filter "label=com.docker.compose.project=demande-dev" \
      --filter "label=com.docker.compose.service=caddy" --format '{{.Names}}' 2>/dev/null | grep -q .; then
      CADDY_RUNNING=1
    fi
  fi
  for port in 80 443; do
    if ss -H -ltn "sport = :$port" 2>/dev/null | grep -q .; then
      if [ "$CADDY_RUNNING" -eq 1 ]; then
        ok "Port $port occupé par Caddy (normal)."
      else
        warn "Port $port occupé par un autre service. Caddy ne pourra pas démarrer."
      fi
    else
      ok "Port $port libre."
    fi
  done
else
  warn "La commande 'ss' est absente : ports non vérifiés."
fi

if [ -f "$ENV_FILE" ]; then
  AD_SERVER="$(env_value AD_SERVER)"
  if [ -n "$AD_SERVER" ]; then
    if getent hosts "$AD_SERVER" >/dev/null 2>&1; then
      ok "Le DNS résout $AD_SERVER."
      AD_PORT="$(env_value AD_PORT)"
      AD_PORT="${AD_PORT:-636}"
      if command -v timeout >/dev/null 2>&1; then
        if timeout 5 bash -c "</dev/tcp/$AD_SERVER/$AD_PORT" 2>/dev/null; then
          ok "Connexion TCP $AD_SERVER:$AD_PORT depuis l'hôte."
        else
          warn "Connexion TCP $AD_SERVER:$AD_PORT impossible depuis l'hôte (firewall ou DNS Docker)."
        fi
      fi
    else
      fail "Le DNS ne résout pas $AD_SERVER."
    fi
  fi
fi

section "Docker Compose"
COMPOSE_OK=0
if [ -f "$ENV_FILE" ] && command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  if docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" config -q 2>/dev/null; then
    ok "Configuration Compose valide."
    COMPOSE_OK=1
  else
    fail "Configuration Compose invalide. Vérifiez deploy/.env."
  fi
fi

if [ "$COMPOSE_OK" -eq 1 ]; then
  echo
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps
  IMAGE_OK=0
  if docker image inspect demande-dev:latest >/dev/null 2>&1; then
    ok "Image demande-dev:latest présente."
    IMAGE_OK=1
  else
    warn "Image demande-dev:latest absente. Lancez : sudo ./deploy/install.sh"
  fi
fi

section "Application"
if [ "$COMPOSE_OK" -eq 1 ] && [ "${IMAGE_OK:-0}" -eq 1 ]; then
  SITE_URL="$(env_value APP_BASE_URL)"
  SITE_URL="${SITE_URL%/}"
  if [ -n "$SITE_URL" ] && health_check "$SITE_URL/health"; then
    ok "GET $SITE_URL/health répond correctement."
  else
    fail "L'application ne répond pas sur ${SITE_URL:-<APP_BASE_URL vide>}."
    echo
    docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" logs --tail=80 db app caddy 2>/dev/null || true
  fi
fi

section "Sauvegarde"
if [ -f /etc/cron.d/demande-dev-backup ]; then
  ok "Tâche cron de sauvegarde présente (02:30)."
else
  warn "Tâche cron de sauvegarde absente. Relancez install.sh."
fi
if command -v systemctl >/dev/null 2>&1; then
  if systemctl is-active --quiet cron 2>/dev/null; then
    ok "Service cron actif."
  else
    warn "Service cron inactif : les sauvegardes automatiques ne tourneront pas."
  fi
fi
if [ -f /var/log/demande-dev-backup.log ]; then
  ok "Dernière ligne du journal de sauvegarde :"
  tail -n 2 /var/log/demande-dev-backup.log 2>/dev/null | sed 's/^/       /'
fi

printf '\nRésultat : %s erreur(s), %s avertissement(s).\n' "$FAILURES" "$WARNINGS"
if [ "$FAILURES" -gt 0 ]; then
  exit 1
fi

#!/bin/sh
set -eu

: "${GUNICORN_BIND:=0.0.0.0:8000}"
: "${GUNICORN_WORKERS:=1}"
: "${GUNICORN_THREADS:=4}"
: "${GUNICORN_TIMEOUT:=960}"
: "${TLS_ENABLED:=0}"
: "${TLS_CERT:=/app/instance/tls/cert.pem}"
: "${TLS_KEY:=/app/instance/tls/key.pem}"

if [ "$TLS_ENABLED" = "1" ]; then
  if [ ! -r "$TLS_CERT" ] || [ ! -r "$TLS_KEY" ]; then
    echo "Certificat TLS introuvable : $TLS_CERT / $TLS_KEY" >&2
    exit 1
  fi
fi

flask --app run.py db upgrade

set -- gunicorn \
  --bind "$GUNICORN_BIND" \
  --workers "$GUNICORN_WORKERS" \
  --threads "$GUNICORN_THREADS" \
  --timeout "$GUNICORN_TIMEOUT" \
  --graceful-timeout 30 \
  --access-logfile - \
  --error-logfile -

if [ "$TLS_ENABLED" = "1" ]; then
  set -- "$@" --certfile "$TLS_CERT" --keyfile "$TLS_KEY"
fi

exec "$@" run:app

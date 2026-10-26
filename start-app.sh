#!/usr/bin/env bash
# Start the dev app from the project venv and wait until it answers.
set -euo pipefail

APP_DIR="/home/maknrdev01/demande-dev"
LOG="/tmp/demande-dev-app.log"
PIDFILE="/tmp/demande-dev-app.pid"

cd "$APP_DIR"

if [ -f .env ] && grep -q '^APP_CONFIG=config.ProductionConfig' .env && [ "${FORCE_DEV:-0}" != "1" ]; then
  echo "Refus de lancer le serveur de développement avec la configuration de production."
  echo "Utilisez : systemctl --user restart demande-dev.service"
  exit 1
fi

# stop any previous instance tracked by pidfile
if [ -f "$PIDFILE" ]; then
  OLD=$(cat "$PIDFILE")
  if kill -0 "$OLD" 2>/dev/null; then
    kill "$OLD" 2>/dev/null || true
    sleep 1
  fi
  rm -f "$PIDFILE"
fi

# free the port if something else is using it
fuser -k 5000/tcp >/dev/null 2>&1 || true
sleep 1

export PYTHONUNBUFFERED=1
export APP_CONFIG="${APP_CONFIG:-config.DevelopmentConfig}"
export FLASK_DEBUG="${FLASK_DEBUG:-1}"

nohup setsid ./venv/bin/python run.py > "$LOG" 2>&1 < /dev/null &
APP_PID=$!
echo "$APP_PID" > "$PIDFILE"

# wait for the server to answer
for i in $(seq 1 25); do
  if curl -sS -m 2 -o /dev/null http://127.0.0.1:5000/ 2>/dev/null; then
    echo "App reachable after ${i}s (pid=$APP_PID)"
    exit 0
  fi
  sleep 1
done

echo "App did not become reachable within 25s"
tail -n 40 "$LOG"
exit 1

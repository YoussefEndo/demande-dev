import json
import logging
import time
import uuid

from flask import g, request
from flask_login import current_user


class JsonFormatter(logging.Formatter):
    def format(self, record):
        donnees = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for cle in ("request_id", "method", "path", "status", "duration_ms", "user_id"):
            if hasattr(record, cle):
                donnees[cle] = getattr(record, cle)
        if record.exc_info:
            donnees["exception"] = self.formatException(record.exc_info)
        return json.dumps(donnees, ensure_ascii=False)


def configurer_journalisation(app):
    if app.config.get("LOG_JSON") and not app.config.get("TESTING"):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        app.logger.handlers = [handler]
        app.logger.propagate = False
        app.logger.setLevel(
            getattr(logging, app.config.get("LOG_LEVEL", "INFO").upper(), logging.INFO)
        )

    if not app.config.get("LOG_REQUESTS") or app.config.get("TESTING"):
        return

    @app.before_request
    def demarrer_requete():
        g.request_id = request.headers.get("X-Request-ID", "")[:64] or uuid.uuid4().hex
        g.request_started_at = time.perf_counter()

    @app.after_request
    def journaliser_requete(response):
        response.headers["X-Request-ID"] = g.get("request_id", "")
        if request.path.startswith("/static/"):
            return response
        duree = (time.perf_counter() - g.get("request_started_at", time.perf_counter())) * 1000
        app.logger.info(
            "requete",
            extra={
                "request_id": g.get("request_id", ""),
                "method": request.method,
                "path": request.path,
                "status": response.status_code,
                "duration_ms": round(duree, 2),
                "user_id": current_user.id if current_user.is_authenticated else None,
            },
        )
        return response

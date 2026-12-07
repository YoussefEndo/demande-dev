import os
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DEV_SECRET_KEY = "dev-secret-key-a-changer"


def _env_bool(nom, defaut=False):
    valeur = os.environ.get(nom)
    if valeur is None:
        return defaut
    return valeur.strip().lower() in {"1", "true", "yes", "on"}


def _env_duree(nom, defaut):
    """Lit une duree type ``8h``, ``30m``, ``45s`` ou un nombre de secondes."""
    valeur = str(os.environ.get(nom, defaut)).strip().lower()
    unites = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    try:
        if valeur and valeur[-1] in unites:
            secondes = int(valeur[:-1]) * unites[valeur[-1]]
        else:
            secondes = int(valeur)
    except (TypeError, ValueError):
        raise ValueError(
            f"{nom} doit etre une duree valide (ex. 8h, 30m, 900s)."
        ) from None
    if secondes <= 0:
        raise ValueError(f"{nom} doit etre strictement positif.")
    return timedelta(seconds=secondes)


class Config:
    ENVIRONMENT = "base"
    SECRET_KEY = os.environ.get("SECRET_KEY") or DEV_SECRET_KEY
    DEBUG = False
    TESTING = False
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///demande_dev.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    LIVRABLES_DOSSIER = os.environ.get("LIVRABLES_DOSSIER") or os.path.join(
        BASE_DIR, "instance", "livrables"
    )
    LIVRABLES_TAILLE_MAX = int(
        os.environ.get("LIVRABLES_TAILLE_MAX", str(20 * 1024 * 1024))
    )
    BACKUP_DIR = os.environ.get("BACKUP_DIR") or os.path.join(
        BASE_DIR, "instance", "backups"
    )
    BACKUP_KEEP = int(os.environ.get("BACKUP_KEEP", "14"))
    AD_AUTH_ENABLED = _env_bool("AD_AUTH_ENABLED", False)
    LOCAL_AUTH_ENABLED = _env_bool("LOCAL_AUTH_ENABLED", True)
    AD_SERVER = os.environ.get("AD_SERVER", "")
    AD_PORT = int(os.environ.get("AD_PORT", "636"))
    AD_USE_SSL = _env_bool("AD_USE_SSL", True)
    AD_USE_STARTTLS = _env_bool("AD_USE_STARTTLS", False)
    AD_BASE_DN = os.environ.get("AD_BASE_DN", "")
    AD_DOMAIN = os.environ.get("AD_DOMAIN", "")
    AD_ADMIN_GROUP_DN = os.environ.get("AD_ADMIN_GROUP_DN", "")
    AD_DEVELOPER_GROUP_DN = os.environ.get("AD_DEVELOPER_GROUP_DN", "")
    AD_BIND_DN = os.environ.get("AD_BIND_DN", "")
    AD_BIND_PASSWORD = os.environ.get("AD_BIND_PASSWORD", "")
    AD_USER_SEARCH_FILTER = os.environ.get(
        "AD_USER_SEARCH_FILTER", "(sAMAccountName={username})"
    )
    AD_CONNECT_TIMEOUT = int(os.environ.get("AD_CONNECT_TIMEOUT", "5"))
    AD_RECEIVE_TIMEOUT = int(os.environ.get("AD_RECEIVE_TIMEOUT", "10"))
    AD_TLS_VALIDATE = _env_bool("AD_TLS_VALIDATE", True)
    AD_CA_CERT_FILE = os.environ.get("AD_CA_CERT_FILE", "")
    AD_GROUP_CONFLICT_POLICY = os.environ.get("AD_GROUP_CONFLICT_POLICY", "deny")
    AD_REVALIDATE_INTERVAL = int(os.environ.get("AD_REVALIDATE_INTERVAL", "300"))
    AD_REVALIDATE_STRICT = _env_bool("AD_REVALIDATE_STRICT", False)
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
    LOG_JSON = _env_bool("LOG_JSON", False)
    LOG_REQUESTS = _env_bool("LOG_REQUESTS", False)
    SMTP_HOST = os.environ.get("SMTP_HOST", "")
    SMTP_PORT = int(os.environ.get("SMTP_PORT", "25"))
    SMTP_USER = os.environ.get("SMTP_USER", "")
    SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
    SMTP_FROM = os.environ.get("SMTP_FROM", "demande-dev@localhost")
    SMTP_USE_TLS = _env_bool("SMTP_USE_TLS", False)
    APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://127.0.0.1:5000").rstrip("/")
    AUTO_CREATE_SCHEMA = False
    INITIALISER_DONNEES = _env_bool("INITIALISER_DONNEES", True)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = _env_duree("SESSION_LIFETIME", "8h")
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    RATELIMIT_ENABLED = False
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    TRUST_PROXY = _env_bool("TRUST_PROXY", False)
    RATELIMIT_HEADERS_ENABLED = True
    LOGIN_RATE_LIMIT = os.environ.get("LOGIN_RATE_LIMIT", "10 per minute")


class DevelopmentConfig(Config):
    ENVIRONMENT = "development"
    DEBUG = _env_bool("FLASK_DEBUG", True)
    AUTO_CREATE_SCHEMA = _env_bool("AUTO_CREATE_SCHEMA", True)


class TestingConfig(Config):
    ENVIRONMENT = "testing"
    TESTING = True
    DEBUG = False
    AUTO_CREATE_SCHEMA = True


class ProductionConfig(Config):
    ENVIRONMENT = "production"
    SECRET_KEY = os.environ.get("SECRET_KEY")
    DEBUG = False
    AUTO_CREATE_SCHEMA = False
    # Production authentication is delegated to Active Directory. Local
    # passwords stay disabled regardless of the environment file.
    LOCAL_AUTH_ENABLED = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    PREFERRED_URL_SCHEME = "https"
    RATELIMIT_ENABLED = True
    LOG_JSON = True
    LOG_REQUESTS = True

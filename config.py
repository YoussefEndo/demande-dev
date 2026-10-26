import os

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DEV_SECRET_KEY = "dev-secret-key-a-changer"


def _env_bool(nom, defaut=False):
    valeur = os.environ.get(nom)
    if valeur is None:
        return defaut
    return valeur.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    ENVIRONMENT = "base"
    SECRET_KEY = os.environ.get("SECRET_KEY") or DEV_SECRET_KEY
    DEBUG = False
    TESTING = False
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///demande_dev.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")
    OLLAMA_TIMEOUT = int(os.environ.get("OLLAMA_TIMEOUT", "180"))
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
    OLLAMA_CONNECT_TIMEOUT = int(os.environ.get("OLLAMA_CONNECT_TIMEOUT", "5"))
    OLLAMA_RETRY_ATTEMPTS = int(os.environ.get("OLLAMA_RETRY_ATTEMPTS", "1"))
    OLLAMA_RETRY_BACKOFF = float(os.environ.get("OLLAMA_RETRY_BACKOFF", "0.5"))
    OLLAMA_CAHIER_TIMEOUT = int(os.environ.get("OLLAMA_CAHIER_TIMEOUT", "900"))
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
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    PREFERRED_URL_SCHEME = "https"
    RATELIMIT_ENABLED = True
    LOG_JSON = True
    LOG_REQUESTS = True

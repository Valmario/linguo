import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _int(name, default):
    return int(os.getenv(name, default))


class Config:
    APP_NAME = "Linguo"
    APP_VERSION = "1.0.0"

    # Sem SECRET_KEY fixa, a sessão (e o vínculo com o histórico) se perde a cada reinício;
    # por isso create_app recusa iniciar sem ela fora do modo debug.
    SECRET_KEY = os.getenv("SECRET_KEY", "")

    # Para PostgreSQL basta trocar a URL: postgresql+psycopg://user:pass@host/linguo
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'instance' / 'linguo.db'}")
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    TRANSLATION_PROVIDER = os.getenv("TRANSLATION_PROVIDER", "google").lower()
    GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
    DEEPL_API_KEY = os.getenv("DEEPL_API_KEY", "")

    MAX_CHARS = _int("MAX_CHARS", 5000)
    PROVIDER_TIMEOUT = _int("PROVIDER_TIMEOUT", 10)
    MAX_CONCURRENT_REQUESTS = _int("MAX_CONCURRENT_REQUESTS", 8)
    LANGUAGES_CACHE_TTL = _int("LANGUAGES_CACHE_TTL", 86400)

    RATELIMIT_DEFAULT = os.getenv("RATELIMIT_DEFAULT", "120 per minute")
    RATELIMIT_TRANSLATE = os.getenv("RATELIMIT_TRANSLATE", "40 per minute;2000 per day")
    # shortcut: limites em memória valem por processo; use redis:// com vários workers.
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True

    MAX_DOC_MB = _int("MAX_DOC_MB", 10)
    MAX_DOC_CHARS = _int("MAX_DOC_CHARS", 600000)
    DOC_RETENTION_DAYS = _int("DOC_RETENTION_DAYS", 7)
    MAX_PAGE_CHARS = _int("MAX_PAGE_CHARS", 30000)
    RATELIMIT_DOCUMENTS = os.getenv("RATELIMIT_DOCUMENTS", "10 per hour")
    RATELIMIT_WEBPAGE = os.getenv("RATELIMIT_WEBPAGE", "15 per minute;200 per day")

    MAX_CONTENT_LENGTH = (MAX_DOC_MB + 1) * 1024 * 1024
    PERMANENT_SESSION_LIFETIME = timedelta(days=365)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
    # Quantos proxies (ex.: o balanceador do Render) ficam na frente do app; 0 = acesso direto.
    TRUSTED_PROXIES = _int("TRUSTED_PROXIES", 0)
    WTF_CSRF_TIME_LIMIT = None


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    SECRET_KEY = "test"

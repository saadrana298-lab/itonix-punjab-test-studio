"""Application configuration.

Values are read from the environment so the same code runs locally,
in Docker and on a production host without edits:

  * ``SECRET_KEY``                — Flask session signing key
  * ``PTS_DATA_DIR``              — where local SQLite/data files live
  * ``PTS_SAVED_TESTS_FILE``      — explicit saved-tests file (CLI/core)
  * ``HOST`` / ``PORT``           — bind address for ``run.py``
  * ``PTS_BOOKS_DIR``             — the books folder (Admin Panel)
  * ``PTS_BOOTSTRAP_ADMIN_EMAIL`` — one-time initial super_admin bootstrap
                                    email (only applies when zero active
                                    super_admin accounts exist)
  * ``PTS_APP_BASE_URL``          — canonical http(s) origin for emailed links
  * ``PTS_MAIL_PROVIDER``         — ``smtp`` or ``dev_outbox`` (dev-only)
  * ``PTS_MAIL_FROM``             — sender address for outbound mail
"""

import os
from pathlib import Path


def _load_dotenv():
    """Read ``KEY=value`` lines from a ``.env`` file, if one exists.

    Looks in the current folder and the project root. Real environment
    variables always win. No extra dependency needed.
    """
    candidates = [Path.cwd() / ".env",
                  Path(__file__).resolve().parents[2] / ".env"]
    for path in candidates:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(),
                                  value.strip().strip('"').strip("'"))
        break


_load_dotenv()


class Config:
    """Base configuration shared by every environment."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
    DATA_DIR = os.environ.get("PTS_DATA_DIR", "")
    SAVED_TESTS_FILE = os.environ.get("PTS_SAVED_TESTS_FILE", "")
    BOOKS_DIR = os.environ.get("PTS_BOOKS_DIR", "")
    # Legacy shared-password env var is ignored for authentication in v3;
    # named platform roles replace shared-password administration.
    ADMIN_PASSWORD = ""
    BOOTSTRAP_ADMIN_EMAIL = os.environ.get("PTS_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
    APP_BASE_URL = os.environ.get("PTS_APP_BASE_URL", "").strip().rstrip("/")
    MAIL_PROVIDER = os.environ.get("PTS_MAIL_PROVIDER", "").strip().lower()
    MAIL_FROM = os.environ.get("PTS_MAIL_FROM", "no-reply@itonix-studio.local").strip()
    SMTP_HOST = os.environ.get("PTS_SMTP_HOST", "").strip()
    SMTP_PORT = int(os.environ.get("PTS_SMTP_PORT", "587"))
    SMTP_USERNAME = os.environ.get("PTS_SMTP_USERNAME", "").strip()
    SMTP_PASSWORD = os.environ.get("PTS_SMTP_PASSWORD", "")
    SMTP_USE_TLS = os.environ.get("PTS_SMTP_USE_TLS", "1") == "1"
    GOOGLE_DRIVE_FOLDER_ID = os.environ.get("PTS_GOOGLE_DRIVE_FOLDER_ID", "").strip()
    GOOGLE_DRIVE_CREDENTIALS_JSON = os.environ.get("PTS_GOOGLE_DRIVE_CREDENTIALS_JSON", "").strip()
    DATABASE_URL = os.environ.get("DATABASE_URL", "")
    CLOUD_STORAGE = os.environ.get("PTS_CLOUD_STORAGE", "0") == "1"
    VERCEL = os.environ.get("VERCEL", "0") == "1"
    MAX_CONTENT_LENGTH = 4 * 1024 * 1024 if VERCEL else 20 * 1024 * 1024
    HOST = os.environ.get("HOST", "127.0.0.1")
    PORT = int(os.environ.get("PORT", "5000"))
    JSON_AS_ASCII = False
    SESSION_COOKIE_SECURE = os.environ.get("PTS_HTTPS", "0") == "1"
    ALLOW_LOCAL_IMPORT = False
    DEFAULT_TIMEZONE = "Asia/Karachi"
    CURRENT_TEXTBOOKS_ONLY = os.environ.get('PTS_CURRENT_TEXTBOOKS_ONLY', '1') == '1'


class DevelopmentConfig(Config):
    DEBUG = True
    ENV_NAME = "development"


class ProductionConfig(Config):
    DEBUG = False
    ENV_NAME = "production"


class TestingConfig(Config):
    TESTING = True
    CURRENT_TEXTBOOKS_ONLY = False  # Legacy fixtures; policy tests enable explicitly.
    DEBUG = False
    ENV_NAME = "testing"
    SECRET_KEY = "testing"
    # Never let a developer's local .env leak into the test run.
    ADMIN_PASSWORD = ""
    BOOTSTRAP_ADMIN_EMAIL = ""
    APP_BASE_URL = ""
    MAIL_PROVIDER = "test_memory"
    MAIL_FROM = "no-reply@example.test"
    SMTP_HOST = ""
    SMTP_USERNAME = ""
    SMTP_PASSWORD = ""
    GOOGLE_DRIVE_FOLDER_ID = ""
    GOOGLE_DRIVE_CREDENTIALS_JSON = ""
    BOOKS_DIR = ""
    DATABASE_URL = ""
    CLOUD_STORAGE = False
    VERCEL = False


CONFIGS = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}


def get_config(name=None):
    """Return the config class named by ``$FLASK_ENV`` or ``name``."""
    name = name or os.environ.get("FLASK_ENV", "production")
    return CONFIGS.get(name, ProductionConfig)

"""Application configuration.

Values are read from the environment so the same code runs locally,
in Docker and on a production host without edits:

  * ``SECRET_KEY``           — Flask session signing key
  * ``PTS_DATA_DIR``         — where the saved-tests library lives
  * ``PTS_SAVED_TESTS_FILE`` — explicit saved-tests file (wins over
                               ``PTS_DATA_DIR``)
  * ``HOST`` / ``PORT``      — bind address for ``run.py``
  * ``PTS_BOOKS_DIR``        — the books folder (Admin Panel)
  * ``PTS_ADMIN_PASSWORD``   — if set, /admin asks for this password;
                               if empty, the Admin Panel is disabled.
                               A signed-in account is also required.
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
    ADMIN_PASSWORD = os.environ.get("PTS_ADMIN_PASSWORD", "")
    DATABASE_URL = os.environ.get("DATABASE_URL", "")
    CLOUD_STORAGE = os.environ.get("PTS_CLOUD_STORAGE", "0") == "1"
    VERCEL = os.environ.get("VERCEL", "0") == "1"
    MAX_CONTENT_LENGTH = 4 * 1024 * 1024 if VERCEL else 20 * 1024 * 1024
    HOST = os.environ.get("HOST", "127.0.0.1")
    PORT = int(os.environ.get("PORT", "5000"))
    JSON_AS_ASCII = False
    SESSION_COOKIE_SECURE = os.environ.get("PTS_HTTPS", "0") == "1"
    ALLOW_LOCAL_IMPORT = False


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "testing"
    # Never let a developer's local .env leak into the test run.
    ADMIN_PASSWORD = ""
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

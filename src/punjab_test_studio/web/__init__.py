"""Web package: the Flask application factory lives in ``app``."""

from .app import create_app

__all__ = ["create_app"]

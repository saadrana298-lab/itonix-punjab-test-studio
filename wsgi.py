"""WSGI entry point for production servers.

    gunicorn wsgi:app
    waitress-serve --port=5000 wsgi:app
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(
    os.path.abspath(__file__)), "src"))

from punjab_test_studio.web import create_app  # noqa: E402

app = create_app("production")

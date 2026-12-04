#!/usr/bin/env python3
"""Run the ITONIX Test Studio web app locally.

    python run.py

Bind address and environment come from ``HOST`` / ``PORT`` /
``FLASK_ENV`` (see ``.env.example``). For production, serve
``wsgi:app`` with a real WSGI server instead — see docs/DEPLOYMENT.md.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(
    os.path.abspath(__file__)), "src"))

from punjab_test_studio.web import create_app  # noqa: E402

app = create_app()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"),
            port=int(os.environ.get("PORT", "5000")),
            debug=os.environ.get("FLASK_ENV") == "development")

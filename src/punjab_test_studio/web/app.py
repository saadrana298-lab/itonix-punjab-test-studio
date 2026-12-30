"""Flask application factory."""

import os

from flask import Flask, jsonify, render_template, request

from ..config import get_config
from ..core.books import books_dir
from .admin import admin_api_bp, admin_bp
from .api import api_bp
from .auth import init_auth
from .board_drafts import drafts
from .billing_routes import billing_api_bp, billing_bp
from .institutes import institute_api_bp, institute_bp
from .routes import web_bp


def create_app(config=None):
    app = Flask(__name__)
    if config is None:
        app.config.from_object(get_config())
    elif isinstance(config, str):
        app.config.from_object(get_config(config))
    else:  # a config class was passed directly
        app.config.from_object(config)

    saved_file = app.config.get("SAVED_TESTS_FILE") or None
    if not saved_file and app.config.get("DATA_DIR"):
        saved_file = os.path.join(app.config["DATA_DIR"],
                                  "punjab_saved_tests.json")
    app.config["SAVED_TESTS_PATH"] = saved_file  # None -> core default

    books_path = app.config.get("BOOKS_DIR") or None
    if not books_path and app.config.get("DATA_DIR"):
        books_path = os.path.join(app.config["DATA_DIR"], "books")
    app.config["BOOKS_PATH"] = books_path or str(books_dir())

    init_auth(app)
    app.register_blueprint(drafts, url_prefix="/api/v1/board-drafts")
    app.register_blueprint(web_bp)
    app.register_blueprint(api_bp, url_prefix="/api/v1")
    app.register_blueprint(billing_bp, url_prefix="/billing")
    app.register_blueprint(billing_api_bp, url_prefix="/api/v1/billing")
    app.register_blueprint(institute_bp, url_prefix="/institutes")
    app.register_blueprint(institute_api_bp, url_prefix="/api/v1/institutes")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(admin_api_bp, url_prefix="/api/v1/admin")

    @app.errorhandler(400)
    def bad_request(error):
        message = getattr(error, "description", "") or \
            "The request could not be processed."
        if request.path.startswith("/api/"):
            return jsonify(error=message), 400
        return render_template("errors/400.html", message=message), 400

    @app.errorhandler(403)
    def forbidden(error):
        message = getattr(error, "description", "") or \
            "You do not have permission to perform this action."
        if request.path.startswith("/api/"):
            return jsonify(error=message), 403
        return render_template("errors/403.html", message=message), 403

    @app.errorhandler(413)
    def too_large(_error):
        if request.path.startswith("/api/"):
            return jsonify(error="The uploaded file is too large."), 413
        return render_template(
            "errors/400.html",
            message="The uploaded file is too large."), 413

    @app.errorhandler(404)
    def not_found(_error):
        if request.path.startswith("/api/"):
            return jsonify(error="Not found."), 404
        return render_template("errors/404.html"), 404

    @app.errorhandler(429)
    def too_many(error):
        message = getattr(error, "description", "") or \
            "Too many requests. Please try again later."
        if request.path.startswith("/api/"):
            return jsonify(error=message), 429
        return render_template("errors/400.html", message=message), 429

    @app.errorhandler(500)
    def server_error(_error):
        if request.path.startswith("/api/"):
            return jsonify(error="Internal server error."), 500
        return render_template("errors/500.html"), 500

    return app


def run_dev_server():
    """Console entry point (``pts-web``): run the development server."""
    app = create_app()
    app.run(host=app.config["HOST"], port=app.config["PORT"],
            debug=app.config.get("DEBUG", False))

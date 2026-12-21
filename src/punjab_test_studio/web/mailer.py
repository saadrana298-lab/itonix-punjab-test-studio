"""Pluggable outbound email delivery with strict production/dev/test isolation.

- In automated tests (``TESTING=True`` or ``MAIL_PROVIDER='test_memory'``),
  messages are captured in ``app.extensions['mail_outbox']`` and never sent
  over the network.
- In local development (``DEBUG=True`` or ``ENV_NAME='development'`` AND
  ``VERCEL=False``), ``MAIL_PROVIDER='dev_outbox'`` stores messages in
  ``app.extensions['dev_mail_outbox']`` so developers can complete verification,
  password reset, and invite flows without real SMTP credentials.
- In production / Vercel, ``dev_outbox`` is hard-blocked and raw tokens are
  never printed to logs.
"""

from email.message import EmailMessage
import smtplib
import ssl
from urllib.parse import urlparse

from flask import current_app, has_request_context, request

from .time_utils import format_display_time, utc_now


def is_dev_outbox_allowed(app=None) -> bool:
    app = app or current_app
    if app.config.get("VERCEL"):
        return False
    if app.config.get("TESTING"):
        return False
    return bool(app.config.get("DEBUG") or app.config.get("ENV_NAME") == "development")


def build_app_url(path: str) -> str:
    """Build an absolute URL using configured APP_BASE_URL (prevents Host-header poisoning in cloud)."""
    clean_path = "/" + path.lstrip("/")
    configured = (current_app.config.get("APP_BASE_URL") or "").strip().rstrip("/")
    if configured:
        parsed = urlparse(configured)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return configured + clean_path
    if current_app.config.get("VERCEL") and not current_app.config.get("TESTING"):
        import os
        vercel_host = (os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") or os.environ.get("VERCEL_URL") or "").strip()
        if vercel_host:
            return f"https://{vercel_host}{clean_path}"
        raise RuntimeError("PTS_APP_BASE_URL must be configured in cloud deployments before building auth links.")
    if has_request_context():
        return request.url_root.rstrip("/") + clean_path
    return "http://127.0.0.1:5000" + clean_path


def send_email(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    category: str = "general",
    dev_link: str | None = None,
) -> dict:
    """Dispatch an email via the active provider without leaking secrets to logs."""
    app = current_app
    provider = (app.config.get("MAIL_PROVIDER") or "").strip().lower()
    record = {
        "to": to_email,
        "subject": subject,
        "text": text_body,
        "category": category,
        "dev_link": dev_link,
        "sent_at": format_display_time(utc_now()),
    }

    # Automated tests never deliver production email.
    if app.config.get("TESTING") or provider == "test_memory":
        outbox = app.extensions.setdefault("mail_outbox", [])
        outbox.append(record)
        return {"delivered": True, "provider": "test_memory"}

    if provider == "dev_outbox":
        if not is_dev_outbox_allowed(app):
            raise RuntimeError("dev_outbox email mode is prohibited in production.")
        outbox = app.extensions.setdefault("dev_mail_outbox", [])
        outbox.append(record)
        if len(outbox) > 30:
            del outbox[:-30]
        return {"delivered": True, "provider": "dev_outbox"}

    if provider == "smtp":
        host = app.config.get("SMTP_HOST") or ""
        if not host:
            return {"delivered": False, "provider": "smtp_unconfigured"}
        msg = EmailMessage()
        msg["From"] = app.config.get("MAIL_FROM") or "no-reply@edu.itonixsolutions.com"
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.set_content(text_body)
        port = int(app.config.get("SMTP_PORT") or 587)
        username = app.config.get("SMTP_USERNAME") or ""
        password = app.config.get("SMTP_PASSWORD") or ""
        use_tls = bool(app.config.get("SMTP_USE_TLS", True))
        if username and not password:
            return {"delivered": False, "provider": "smtp_unconfigured"}
        try:
            if port == 465:
                connection = smtplib.SMTP_SSL(host, port, timeout=15, context=ssl.create_default_context())
            else:
                connection = smtplib.SMTP(host, port, timeout=15)
            with connection as server:
                if port != 465 and use_tls:
                    server.starttls(context=ssl.create_default_context())
                if username:
                    server.login(username, password)
                server.send_message(msg)
        except OSError as exc:
            app.logger.error("SMTP failed category=%s reason=%s", category, type(exc).__name__)
            return {"delivered": False, "provider": "smtp"}
        print("SMTP accepted category=%s" % category, flush=True)
        return {"delivered": True, "provider": "smtp"}

    # No provider configured: allow explicit local-dev capture only outside prod.
    if is_dev_outbox_allowed(app):
        outbox = app.extensions.setdefault("dev_mail_outbox", [])
        outbox.append(record)
        if len(outbox) > 30:
            del outbox[:-30]
        return {"delivered": True, "provider": "dev_outbox"}

    return {"delivered": False, "provider": "unconfigured"}

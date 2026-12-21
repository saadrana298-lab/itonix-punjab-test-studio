from unittest.mock import patch
import ssl

import pytest
from flask import Flask
from punjab_test_studio.web.mailer import send_email


@pytest.mark.parametrize("port", [465, 587])
def test_encrypted_smtp(port):
    app = Flask(__name__)
    app.config.update(MAIL_PROVIDER="smtp", SMTP_HOST="mail.example.org", SMTP_PORT=port,
                      SMTP_USERNAME="sender@example.org", SMTP_PASSWORD="dummy", SMTP_USE_TLS=True)
    with app.app_context(), patch("smtplib.SMTP_SSL") as implicit, patch("smtplib.SMTP") as explicit:
        result = send_email(to_email="user@example.org", subject="Test", text_body="Test")
        selected, unused = (implicit, explicit) if port == 465 else (explicit, implicit)
        unused.assert_not_called()
        server = selected.return_value.__enter__.return_value
        calls = [c[0] for c in server.method_calls]
        assert calls == ([] if port == 465 else ["starttls"]) + ["login", "send_message"]
        context = (selected if port == 465 else server.starttls).call_args.kwargs["context"]
        assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
        assert result["delivered"]


def test_missing_smtp_password():
    app = Flask(__name__)
    app.config.update(MAIL_PROVIDER="smtp", SMTP_HOST="mail.example.org", SMTP_PORT=465,
                      SMTP_USERNAME="sender@example.org", SMTP_PASSWORD="")
    with app.app_context(), patch("smtplib.SMTP_SSL") as smtp:
        assert not send_email(to_email="user@example.org", subject="Test", text_body="Test")["delivered"]
        smtp.assert_not_called()


def test_smtp_failure_redacts_details(caplog):
    app = Flask(__name__)
    app.config.update(MAIL_PROVIDER="smtp", SMTP_HOST="mail.example.org", SMTP_PORT=465)
    with app.app_context(), patch("smtplib.SMTP_SSL", side_effect=TimeoutError("private")):
        assert not send_email(to_email="user@example.org", subject="Test", text_body="Test")["delivered"]
        assert "private" not in caplog.text
        assert "TimeoutError" in caplog.text

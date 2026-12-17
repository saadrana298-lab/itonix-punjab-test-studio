"""The production plans and private database storage work without a Blob token."""
import io

from flask.testing import FlaskClient

from punjab_test_studio.web.branding import read_logo_bytes, store_sanitized_logo
from punjab_test_studio.web.database import db
from test_phase3_billing import _configure_checkout, _make_png_bytes
from test_security import register


def test_two_plans_private_checkout_and_approval(app, client, monkeypatch):
    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    app.config["CLOUD_STORAGE"] = True
    buyer = FlaskClient(app)
    csrf = register(buyer, "buyer599@example.test")
    status = buyer.get("/api/v1/billing/status").get_json()
    assert [p["code"] for p in status["plans"]] == ["free", "premium_teacher"]
    premium = status["plans"][1]
    assert (premium["price_minor"], premium["duration_days"], premium["currency"]) == (59900, 30, "PKR")
    assert not premium["checkout_ready"]
    assert status["entitlement"]["free_remaining"] == 15
    _configure_checkout(client, premium_price="599")
    html = buyer.get("/billing", follow_redirects=True).get_data(as_text=True)
    assert "Rs. 599" in html and "Submit for verification" in html
    assert "Institute Plan" not in html
    png = _make_png_bytes()

    def submit(amount):
        return buyer.post("/api/v1/billing/payments", data={
            "plan_code": "premium_teacher", "transaction_reference": "PAY-599-TEST",
            "paid_amount": amount, "payment_date": "2026-12-01",
            "receipt": (io.BytesIO(png), "proof.png"),
        }, headers={"X-CSRF-Token": csrf})

    for amount in ("NaN", "598", "600", "599.001"):
        assert submit(amount).status_code == 400
    payment = submit("599.00")
    assert payment.status_code == 201
    pid = payment.get_json()["payment"]["id"]
    assert buyer.get(f"/billing/receipts/{pid}").data == png
    assert not buyer.get("/api/v1/me").get_json()["entitlement"]["unlimited"]
    result = client.post(f"/api/v1/admin/billing/payments/{pid}/approve", json={"reason": "Verified in test"})
    assert result.status_code == 200
    ent = buyer.get("/api/v1/billing/status").get_json()["entitlement"]
    assert ent["remaining_days"] == 30 and ent["unlimited"] and ent["has_custom_branding"]
    with app.app_context(), db().transaction():
        key = store_sanitized_logo(png)["storage_key"]
        assert read_logo_bytes(key).startswith(b"\x89PNG")
        assert db().execute("SELECT count(*) AS n FROM private_uploads").fetchone()["n"] == 2

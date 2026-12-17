"""Personal membership administration and branding regression checks."""
from datetime import timedelta

import pymupdf
import pytest
from flask.testing import FlaskClient

from punjab_test_studio.web.database import db
from punjab_test_studio.web.pdf_export import paper_pdf
from punjab_test_studio.web.time_utils import utc_now
from test_pdf_flow import sample
from test_security import register


def test_directory_lifecycle_and_filters(client, app):
    teacher = FlaskClient(app)
    csrf = register(teacher, "maths@example.test")
    uid = teacher.get("/api/v1/me").json["user"]["id"]
    admin_id = client.get("/api/v1/me").json["user"]["id"]
    endpoint = f"/admin/users/{uid}/membership?q=maths"
    assert teacher.get("/admin/users").status_code == 403
    assert teacher.post(endpoint, data={"csrf_token": csrf}).status_code == 403
    assert "maths@example.test" in client.get("/admin/?plan=free").text
    assert "maths@example.test" not in client.get("/admin/users?plan=premium").text

    def change(action, sid, reason="Demo trial"):
        return client.post(endpoint, data=dict(action=action, subscription_id=sid, reason=reason),
                           follow_redirects=True).text

    def current_id():
        with app.app_context():
            return db().execute("SELECT id FROM subscriptions WHERE user_id=? AND status='active'", (uid,)).fetchone()["id"]

    assert "enter a reason" in change("grant", 0, "")
    assert "Premium activated" in change("grant", 0)
    sid = current_id()
    assert "Membership changed" in change("grant", 0)
    assert "maths@example.test" in client.get("/admin/users?plan=premium&q=MATHS").text
    assert "maths@example.test" not in client.get("/admin/users?plan=expiring").text
    assert "Premium extended" in change("extend", sid)
    assert "Membership changed" in change("extend", sid)
    assert teacher.get("/api/v1/me").json["entitlement"]["remaining_days"] == 60
    sid = current_id()
    wrong_user = client.post(f"/admin/users/{admin_id}/membership", data=dict(
        action="revoke", subscription_id=sid, reason="Wrong target"), follow_redirects=True)
    assert "Membership changed" in wrong_user.text
    assert teacher.get("/api/v1/me").json["entitlement"]["unlimited"]
    assert "Premium ended" in change("revoke", sid)
    assert teacher.get("/api/v1/me").json["entitlement"]["free_remaining"] == 15
    assert "Premium activated" in change("grant", 0)
    for days, plan in [(3, "expiring"), (-1, "free")]:
        with app.app_context():
            db().execute("UPDATE subscriptions SET expires_at=? WHERE user_id=? AND status='active'",
                         (db().ts(utc_now()+timedelta(days=days)), uid))
        assert "maths@example.test" in client.get("/admin/users?plan="+plan).text
    with app.app_context():
        assert db().execute("SELECT count(*) n FROM audit_events WHERE action LIKE 'billing.%'").fetchone()["n"] == 4
        assert db().execute("SELECT count(*) n FROM payment_submissions").fetchone()["n"] == 0
    assert "Premium activated" in change("grant", 0)


def test_suspended_user_cannot_be_upgraded(client, app):
    c = FlaskClient(app)
    register(c, "inactive@example.test")
    uid = c.get("/api/v1/me").json["user"]["id"]
    client.post(f"/admin/users/{uid}/status", data=dict(status="suspended", reason="Testing"))
    resp = client.post(f"/admin/users/{uid}/membership", data=dict(
        action="grant", subscription_id=0, reason="Test suspension"), follow_redirects=True)
    assert "Activate the user account" in resp.text


@pytest.mark.parametrize("medium", ["English Medium", "Urdu Medium", "Bilingual"])
def test_text_watermark_modes(medium):
    paper = sample(1, 1, medium)
    paper["branding"] = dict(is_custom=True, display_name="Test Academy", watermark_text="PROOF",
                             watermark_mode="text", watermark_opacity=0.08)
    with pymupdf.open(stream=paper_pdf(paper), filetype="pdf") as doc:
        assert "PROOF" in doc[0].get_text()
        mark = [s for s in doc[0].get_texttrace() if s["opacity"] < 0.99]
        assert any(abs(s["opacity"] - 0.08) < 0.01 for s in mark)
    paper["branding"]["watermark_mode"] = "none"
    with pymupdf.open(stream=paper_pdf(paper), filetype="pdf") as doc:
        assert "PROOF" not in doc[0].get_text()

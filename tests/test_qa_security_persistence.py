"""Phase 3 QA: Security, SQLi/XSS, malicious uploads, cross-tenant access, audit trails, and migrations."""

import io
import sqlite3

from flask.testing import FlaskClient
from PIL import Image
import pytest

from punjab_test_studio.web.billing import (
    PREMIUM_PLAN_CODE,
    approve_payment_submission,
    grant_complimentary_membership,
    submit_manual_payment,
    update_billing_settings,
    update_plan_config,
)
from punjab_test_studio.web.database import CURRENT_SCHEMA_VERSION, Database, db, migrate
from punjab_test_studio.web.time_utils import utc_now
from test_security import register


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (32, 32), (16, 47, 45, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _promote_super_admin(app, email: str) -> dict:
    with app.app_context():
        with db().transaction():
            db().execute("UPDATE users SET platform_role='super_admin' WHERE email=?", (email,))
        return dict(db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone())


def _user_by_email(app, email: str) -> dict:
    with app.app_context():
        return dict(db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone())


def test_sqli_and_stored_xss_escaped_across_v3_surfaces(app):
    admin_c = FlaskClient(app)
    csrf_a = register(admin_c, "sec-admin@example.test")
    admin = _promote_super_admin(app, "sec-admin@example.test")

    sqli = "'; DROP TABLE users; --"
    xss = "<img src=x onerror=alert(1)><script>evil()</script>"

    with app.app_context():
        grant_complimentary_membership(
            scope_type="user",
            target_id=admin["id"],
            plan_code=PREMIUM_PLAN_CODE,
            duration_days=30,
            actor=admin,
            reason="XSS & SQLi test",
        )

    # 1. Branding XSS & SQLi payload stored as data, escaped on render.
    b_resp = admin_c.post(
        "/api/v1/branding",
        data={
            "display_name": f"{xss} {sqli}",
            "footer_text": f"Footer {xss}",
            "address": sqli,
        },
        headers={"X-CSRF-Token": csrf_a},
    )
    assert b_resp.status_code == 200
    b_html = admin_c.get("/branding").get_data(as_text=True)
    assert "<script>evil()</script>" not in b_html
    assert "<img src=x onerror=alert(1)>" not in b_html

    # 2. Pattern name XSS escaped in /patterns.
    p_resp = admin_c.post(
        "/api/v1/patterns",
        json={
            "name": f"Pattern {xss}",
            "level": "10",
            "subject": "Physics",
            "sections": [{"kind": "mcq", "print_count": 2, "attempt_count": 2, "marks_each": 1}],
        },
        headers={"X-CSRF-Token": csrf_a},
    )
    assert p_resp.status_code == 201
    pat_html = admin_c.get("/patterns").get_data(as_text=True)
    assert "<script>evil()</script>" not in pat_html

    # 3. Generate paper + edit wording with XSS/SQLi -> rendered escaped, users table intact!
    gen = admin_c.post(
        "/api/v1/papers",
        json={"level": "10", "subject": "Physics", "mcq_count": 1, "short_count": 1, "long_count": 0, "title": xss},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert gen.status_code == 200
    pub_id = gen.get_json()["public_id"]
    edit = admin_c.patch(
        f"/api/v1/documents/{pub_id}",
        json={"expected_revision": 1, "shorts": [{"text": f"Q1 {xss} {sqli}", "marks": 2}]},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert edit.status_code == 200
    paper_html = admin_c.get(f"/paper/{pub_id}").get_data(as_text=True)
    assert "<script>evil()</script>" not in paper_html
    assert "<img src=x onerror=alert(1)>" not in paper_html

    # 4. Admin search with SQLi string does not crash or drop tables.
    srch = admin_c.get(f"/admin/users?q={sqli}")
    assert srch.status_code == 200
    with app.app_context():
        assert db().execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] >= 1


@pytest.mark.parametrize(
    "payload,filename",
    [
        (b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "logo.svg"),
        (b"\x89PNG\r\n\x1a\nCORRUPT-BODY", "fake.png"),
        (b"<html><body>not an image</body></html>", "../../evil.png"),
        (b"%PDF-1.4 fake pdf", "logo.pdf"),
    ],
)
def test_malicious_logo_and_receipt_uploads_rejected(app, payload, filename):
    admin_c = FlaskClient(app)
    csrf = register(admin_c, "upload-sec@example.test")
    admin = _promote_super_admin(app, "upload-sec@example.test")

    with app.app_context():
        grant_complimentary_membership(
            scope_type="user", target_id=admin["id"], plan_code=PREMIUM_PLAN_CODE,
            duration_days=30, actor=admin, reason="Upload test",
        )
        update_billing_settings(
            payment_instructions="Bank test", support_contact="s@example.test", checkout_enabled=True, actor=admin
        )
        update_plan_config(
            code=PREMIUM_PLAN_CODE, price_major="1500", currency="PKR", billing_enabled=True,
            default_seat_limit=None, actor=admin,
        )

    # All 4 payloads must fail logo upload (400).
    r_logo = admin_c.post(
        "/api/v1/branding",
        data={"display_name": "Academy", "logo": (io.BytesIO(payload), filename)},
        headers={"X-CSRF-Token": csrf},
        content_type="multipart/form-data",
    )
    assert r_logo.status_code == 400

    # Non-PDF payloads must fail receipt upload (400).
    if not payload.startswith(b"%PDF-"):
        r_rec = admin_c.post(
            "/api/v1/billing/payments",
            data={
                "plan_code": PREMIUM_PLAN_CODE,
                "transaction_reference": "REF-MAL-001",
                "paid_amount": "1500",
                "payment_date": utc_now().date().isoformat(),
                "receipt": (io.BytesIO(payload), filename),
            },
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        assert r_rec.status_code == 400


def test_cross_user_receipt_paper_and_branding_isolation_and_audit_trail(app):
    admin_c = FlaskClient(app)
    csrf_admin = register(admin_c, "audit-admin@example.test")
    admin = _promote_super_admin(app, "audit-admin@example.test")

    alice_c = FlaskClient(app)
    csrf_alice = register(alice_c, "alice-sec@example.test")
    alice = _user_by_email(app, "alice-sec@example.test")

    bob_c = FlaskClient(app)
    register(bob_c, "bob-sec@example.test")

    with app.app_context():
        update_billing_settings(
            payment_instructions="Bank test", support_contact="s@example.test", checkout_enabled=True, actor=admin
        )
        update_plan_config(
            code=PREMIUM_PLAN_CODE, price_major="1500", currency="PKR", billing_enabled=True,
            default_seat_limit=None, actor=admin,
        )
        sub = submit_manual_payment(
            user=alice, plan_code=PREMIUM_PLAN_CODE, transaction_reference="REF-ISO-999",
            paid_amount_major="1500", payment_date_str=utc_now().date().isoformat(),
            receipt_bytes=_png_bytes(), receipt_filename="alice_receipt.png",
        )
        approve_payment_submission(sub["id"], reviewer=admin, reason="Verified ledger")

    # Alice uploads custom logo and generates branded paper.
    assert alice_c.post(
        "/api/v1/branding",
        data={"display_name": "Alice Private Academy", "logo": (io.BytesIO(_png_bytes()), "logo.png")},
        headers={"X-CSRF-Token": csrf_alice},
        content_type="multipart/form-data",
    ).status_code == 200
    gen = alice_c.post(
        "/api/v1/papers",
        json={"level": "10", "subject": "Physics", "mcq_count": 2, "short_count": 0, "long_count": 0},
        headers={"X-CSRF-Token": csrf_alice},
    )
    assert gen.status_code == 200
    pub_id = gen.get_json()["public_id"]

    # Bob is blocked from Alice's receipt, acknowledgement, paper, edit API, PDF, and paper logo!
    assert bob_c.get(f"/billing/receipts/{sub['id']}").status_code == 403
    assert bob_c.get(f"/billing/payments/{sub['id']}/acknowledgement").status_code == 403
    assert bob_c.get(f"/paper/{pub_id}").status_code == 404
    assert bob_c.get(f"/paper/{pub_id}/paper.pdf").status_code == 404
    assert bob_c.get(f"/paper/{pub_id}/logo").status_code == 404
    assert bob_c.get(f"/api/v1/documents/{pub_id}").status_code == 404

    # Admin updates Alice's role -> audit trail records payment, approval, branding, and role change!
    role_resp = admin_c.post(
        f"/api/v1/admin/users/{alice['id']}/role",
        json={"role": "content_reviewer", "reason": "Promoted to content reviewer"},
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert role_resp.status_code == 200
    events = admin_c.get("/api/v1/admin/audit?limit=50").get_json()["events"]
    actions = {e["action"] for e in events}
    assert "billing.payment_submitted" in actions
    assert "billing.payment_approved" in actions
    assert "branding.updated" in actions
    assert "admin.user_role_changed" in actions


def test_sqlite_migrations_idempotent_and_transaction_rollback(tmp_path):
    db_file = tmp_path / "mig_test.sqlite3"
    conn = Database({"DATABASE": str(db_file)})
    try:
        migrate(conn)
        migrate(conn)  # Re-running must be strictly idempotent.
        ver = conn.execute("SELECT version FROM schema_version ORDER BY version DESC LIMIT 1").fetchone()["version"]
        assert ver == CURRENT_SCHEMA_VERSION == 8

        # Rollback integrity: exception inside transaction leaves zero rows committed.
        with pytest.raises(RuntimeError):
            with conn.transaction():
                conn.execute(
                    "INSERT INTO audit_events(action, target_type, target_id, created_at) VALUES (?, ?, ?, ?)",
                    ("rollback.test", "system", "1", conn.ts()),
                )
                raise RuntimeError("boom")
        count = conn.execute("SELECT COUNT(*) AS n FROM audit_events WHERE action='rollback.test'").fetchone()["n"]
        assert count == 0
    finally:
        conn.close()
    # Confirm database file integrity check passes.
    raw = sqlite3.connect(str(db_file))
    try:
        assert raw.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        raw.close()

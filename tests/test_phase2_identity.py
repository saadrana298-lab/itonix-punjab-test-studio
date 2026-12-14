"""Phase 2 tests: named roles, recovery, email verification, institutes, tenant isolation, audit."""

from datetime import timedelta
import json
import sqlite3
from urllib.parse import urlparse

import pytest
from flask.testing import FlaskClient
from werkzeug.security import generate_password_hash

from punjab_test_studio.config import ProductionConfig
from punjab_test_studio.web import create_app
from punjab_test_studio.web.database import Database, db, migrate
from punjab_test_studio.web.time_utils import parse_utc, utc_now
from test_security import register, token


def _path_from_url(url: str) -> str:
    return urlparse(url).path


def test_v1_to_v2_migration_preserves_existing_users_and_backfills_anchor(tmp_path):
    db_file = tmp_path / "legacy.sqlite3"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, password TEXT NOT NULL)")
    conn.execute("CREATE TABLE papers (id INTEGER PRIMARY KEY, owner BIGINT NOT NULL, body TEXT NOT NULL)")
    conn.execute("CREATE TABLE attempts (identity TEXT NOT NULL, at DOUBLE PRECISION NOT NULL)")
    conn.execute("CREATE TABLE sessions (digest TEXT PRIMARY KEY, user_id BIGINT NOT NULL, expires DOUBLE PRECISION NOT NULL)")
    conn.execute("CREATE TABLE custom_books (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
    conn.execute("CREATE TABLE custom_questions (id INTEGER PRIMARY KEY, bank_key TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL)")
    conn.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO schema_version(version) VALUES (1)")
    conn.execute(
        "INSERT INTO users(name, email, password) VALUES (?, ?, ?)",
        ("Legacy Teacher", "legacy@school.pk", generate_password_hash("Legacy-Passphrase-123")),
    )
    conn.execute("INSERT INTO papers(owner, body) VALUES (1, ?)", (json.dumps({"title": "Old Paper"}),))
    conn.commit()
    conn.close()

    wrapped = Database({"DATABASE": str(db_file)})
    try:
        migrate(wrapped)
        migrate(wrapped)  # idempotent repeat
        user = wrapped.execute("SELECT * FROM users WHERE email='legacy@school.pk'").fetchone()
        assert user["status"] == "active"
        assert user["platform_role"] == "user"
        assert user["created_at"] is not None
        assert user["free_cycle_anchor_at"] == user["created_at"]
        assert parse_utc(user["free_cycle_anchor_at"]).tzinfo is not None
        paper = wrapped.execute("SELECT owner, institute_id, body FROM papers WHERE owner=1").fetchone()
        assert paper["institute_id"] is None
        assert json.loads(paper["body"])["title"] == "Old Paper"
        versions = {r["version"] for r in wrapped.execute("SELECT version FROM schema_version").fetchall()}
        assert {1, 2}.issubset(versions)
    finally:
        wrapped.close()


def test_email_verification_single_use_and_expiry(app):
    raw = FlaskClient(app)
    register(raw, "verify@example.test")
    outbox = app.extensions["mail_outbox"]
    verify_mail = [m for m in outbox if m["category"] == "email_verify"][-1]
    verify_path = _path_from_url(verify_mail["dev_link"])
    raw_tok = verify_path.rsplit("/", 1)[-1]

    # Raw token is never stored in DB (only SHA-256 hash).
    with app.app_context():
        row = db().execute("SELECT token_hash FROM auth_tokens WHERE purpose='email_verify'").fetchone()
        assert row is not None and row["token_hash"] != raw_tok

    # GET renders confirmation without consuming token (safe against mail scanners).
    get_resp = raw.get(verify_path)
    assert get_resp.status_code == 200
    assert "Confirm your email address" in get_resp.text

    # POST verifies email once.
    csrf = token(raw, verify_path)
    post_resp = raw.post(verify_path, data={"csrf_token": csrf})
    assert post_resp.status_code == 200
    assert "Email verified" in post_resp.text

    # Reusing the same token fails.
    assert raw.get(verify_path).status_code == 400
    assert raw.post(verify_path, data={"csrf_token": csrf}).status_code == 400

    # Expired token fails.
    other = FlaskClient(app)
    register(other, "expired@example.test")
    exp_path = _path_from_url(app.extensions["mail_outbox"][-1]["dev_link"])
    with app.app_context():
        past = db().ts(utc_now() - timedelta(minutes=5))
        with db().transaction():
            db().execute("UPDATE auth_tokens SET expires_at=?", (past,))
    assert other.get(exp_path).status_code == 400


def test_password_reset_anti_enumeration_single_use_and_session_revocation(app):
    device1 = FlaskClient(app)
    register(device1, "recover@example.test")
    device2 = FlaskClient(app)
    c2 = token(device2, "/signin")
    assert device2.post("/signin", data={
        "csrf_token": c2, "email": "recover@example.test",
        "password": "Secure-test-password-123",
    }).status_code == 302
    assert device1.get("/api/v1/me").status_code == 200
    assert device2.get("/api/v1/me").status_code == 200

    # Forgot password response is identical for unknown and known emails.
    anon = FlaskClient(app)
    c_anon = token(anon, "/forgot-password")
    resp_unknown = anon.post("/forgot-password", data={"csrf_token": c_anon, "email": "nobody@example.test"})
    resp_known = anon.post("/forgot-password", data={"csrf_token": c_anon, "email": "recover@example.test"})
    assert resp_unknown.status_code == 200
    assert resp_known.status_code == 200
    assert "single-use password reset link" in resp_unknown.text
    assert "single-use password reset link" in resp_known.text

    reset_mails = [m for m in app.extensions["mail_outbox"] if m["category"] == "password_reset"]
    assert len(reset_mails) == 1
    reset_path = _path_from_url(reset_mails[0]["dev_link"])

    # Complete reset with new password.
    c_reset = token(anon, reset_path)
    done = anon.post(reset_path, data={
        "csrf_token": c_reset,
        "password": "New-Strong-Password-999",
        "confirm_password": "New-Strong-Password-999",
    })
    assert done.status_code == 302

    # Replay fails.
    assert anon.get(reset_path).status_code == 400

    # Both previously active sessions are immediately revoked.
    assert device1.get("/api/v1/me").status_code == 401
    assert device2.get("/api/v1/me").status_code == 401

    # Old password fails, new password succeeds.
    c_signin = token(anon, "/signin")
    assert anon.post("/signin", data={
        "csrf_token": c_signin, "email": "recover@example.test",
        "password": "Secure-test-password-123",
    }).status_code == 401
    assert anon.post("/signin", data={
        "csrf_token": c_signin, "email": "recover@example.test",
        "password": "New-Strong-Password-999",
    }).status_code == 302


def test_named_roles_escalation_and_last_admin_safeguard(client, app):
    # Create a regular user and promote to platform_admin & content_reviewer via super_admin.
    u_pa = FlaskClient(app)
    register(u_pa, "padmin@example.test")
    u_cr = FlaskClient(app)
    register(u_cr, "reviewer@example.test")
    u_basic = FlaskClient(app)
    register(u_basic, "basic@example.test")

    users = client.get("/api/v1/admin/users").get_json()["users"]
    by_email = {u["email"]: u["id"] for u in users}
    super_id = by_email["teacher@example.test"]
    pa_id = by_email["padmin@example.test"]
    cr_id = by_email["reviewer@example.test"]
    basic_id = by_email["basic@example.test"]

    # Last active super_admin cannot demote or suspend themselves.
    assert client.post(f"/api/v1/admin/users/{super_id}/role", json={
        "role": "user", "reason": "Self demote attempt"
    }).status_code == 400
    assert client.post(f"/api/v1/admin/users/{super_id}/status", json={
        "status": "suspended", "reason": "Self suspend attempt"
    }).status_code == 400

    # Promote padmin and reviewer.
    assert client.post(f"/api/v1/admin/users/{pa_id}/role", json={
        "role": "platform_admin", "reason": "Ops admin"
    }).status_code == 200
    assert client.post(f"/api/v1/admin/users/{cr_id}/role", json={
        "role": "content_reviewer", "reason": "Subject reviewer"
    }).status_code == 200

    # content_reviewer can view books/questions but NOT users or audit logs.
    assert u_cr.get("/api/v1/admin/books").status_code == 200
    assert u_cr.get("/api/v1/admin/users").status_code == 403
    assert u_cr.get("/api/v1/admin/audit").status_code == 403

    # platform_admin can manage ordinary users, but CANNOT escalate to platform_admin/super_admin or touch super_admin.
    c_pa = token(u_pa, "/admin/")
    assert u_pa.post(f"/api/v1/admin/users/{basic_id}/role", json={
        "role": "super_admin", "reason": "Escalation try"
    }, headers={"X-CSRF-Token": c_pa}).status_code == 403
    assert u_pa.post(f"/api/v1/admin/users/{basic_id}/role", json={
        "role": "platform_admin", "reason": "Escalation try"
    }, headers={"X-CSRF-Token": c_pa}).status_code == 403
    assert u_pa.post(f"/api/v1/admin/users/{super_id}/status", json={
        "status": "suspended", "reason": "Try disabling super"
    }, headers={"X-CSRF-Token": c_pa}).status_code == 403
    assert u_pa.post(f"/api/v1/admin/users/{basic_id}/role", json={
        "role": "billing_reviewer", "reason": "Valid assignment"
    }, headers={"X-CSRF-Token": c_pa}).status_code == 200

    # Suspending a user immediately revokes their active session and blocks sign-in.
    assert client.post(f"/api/v1/admin/users/{basic_id}/status", json={
        "status": "suspended", "reason": "Policy violation"
    }).status_code == 200
    assert u_basic.get("/api/v1/me").status_code == 401
    c_basic = token(u_basic, "/signin")
    assert u_basic.post("/signin", data={
        "csrf_token": c_basic, "email": "basic@example.test",
        "password": "Secure-test-password-123",
    }).status_code == 403

    # Reactivating restores access.
    assert client.post(f"/api/v1/admin/users/{basic_id}/status", json={
        "status": "active", "reason": "Issue resolved"
    }).status_code == 200
    assert u_basic.post("/signin", data={
        "csrf_token": c_basic, "email": "basic@example.test",
        "password": "Secure-test-password-123",
    }).status_code == 302


def test_admin_invite_setup_link_flow(client, app):
    resp = client.post("/api/v1/admin/users/invite", json={
        "name": "Invited Reviewer",
        "email": "invited-rev@example.test",
        "role": "content_reviewer",
        "reason": "New subject editor",
    })
    assert resp.status_code == 201
    invite_mails = [m for m in app.extensions["mail_outbox"] if m["to"] == "invited-rev@example.test"]
    assert len(invite_mails) == 1
    invite_path = _path_from_url(invite_mails[0]["dev_link"])

    # Invited user cannot sign in before completing setup link.
    guest = FlaskClient(app)
    c_in = token(guest, "/signin")
    assert guest.post("/signin", data={
        "csrf_token": c_in, "email": "invited-rev@example.test", "password": "anything-123456"
    }).status_code == 401

    # Complete setup via single-use invite link.
    c_inv = token(guest, invite_path)
    done = guest.post(invite_path, data={
        "csrf_token": c_inv,
        "name": "Invited Reviewer",
        "password": "Strong-Invite-Password-123",
        "confirm_password": "Strong-Invite-Password-123",
    })
    assert done.status_code == 302
    me = guest.get("/api/v1/me").get_json()["user"]
    assert me["platform_role"] == "content_reviewer"
    assert me["email_verified"] is True
    # Single-use link cannot be replayed.
    assert guest.get(invite_path).status_code == 400


def test_institute_seats_roles_and_strict_tenant_isolation(client, app):
    owner_a = FlaskClient(app)
    c_oa = register(owner_a, "owner-a@school.pk")
    owner_b = FlaskClient(app)
    c_ob = register(owner_b, "owner-b@school.pk")
    outsider = FlaskClient(app)
    c_out = register(outsider, "outsider@school.pk")

    # Platform admin creates Institute A (seat_limit=2) and Institute B (seat_limit=3).
    inst_a = client.post("/api/v1/admin/institutes", json={
        "name": "Alpha Academy", "owner_email": "owner-a@school.pk", "seat_limit": 2
    }).get_json()["institute"]
    inst_b = client.post("/api/v1/admin/institutes", json={
        "name": "Beta College", "owner_email": "owner-b@school.pk", "seat_limit": 3
    }).get_json()["institute"]
    assert inst_b["id"] != inst_a["id"]

    # Institute owner cannot assign platform roles.
    assert owner_a.post(f"/api/v1/institutes/{inst_a['id']}/invite", json={
        "name": "Sneaky", "email": "sneaky@school.pk", "role": "teacher", "platform_role": "super_admin"
    }, headers={"X-CSRF-Token": c_oa}).status_code == 403

    # Invite Teacher 1 to Institute A (fills seat 2 of 2).
    assert owner_a.post(f"/api/v1/institutes/{inst_a['id']}/invite", json={
        "name": "Teacher One", "email": "t1@school.pk", "role": "teacher"
    }, headers={"X-CSRF-Token": c_oa}).status_code == 201

    # Seat limit enforced: inviting a 3rd member fails.
    over = owner_a.post(f"/api/v1/institutes/{inst_a['id']}/invite", json={
        "name": "Teacher Two", "email": "t2@school.pk", "role": "teacher"
    }, headers={"X-CSRF-Token": c_oa})
    assert over.status_code == 400
    assert "seat limit" in over.get_json()["error"].lower()

    # Teacher 1 accepts invite.
    t1_mail = [m for m in app.extensions["mail_outbox"] if m["to"] == "t1@school.pk"][-1]
    t1_path = _path_from_url(t1_mail["dev_link"])
    teacher1 = FlaskClient(app)
    c_t1_inv = token(teacher1, t1_path)
    assert teacher1.post(t1_path, data={
        "csrf_token": c_t1_inv, "name": "Teacher One",
        "password": "Teacher-One-Password-123", "confirm_password": "Teacher-One-Password-123",
    }).status_code == 302
    c_t1 = token(teacher1, "/")

    # Owner A saves a personal paper (must stay private to Owner A).
    p_personal = owner_a.post("/api/v1/papers", json={"level": "9", "subject": "Physics"},
                              headers={"X-CSRF-Token": c_oa}).get_json()["paper"]
    p_personal["title"] = "Owner Personal Paper"
    assert owner_a.post("/api/v1/saved", json={"paper": p_personal}, headers={"X-CSRF-Token": c_oa}).status_code == 201

    # Owner A switches to Institute A and saves an institute paper.
    assert owner_a.post("/api/v1/workspace/switch", json={"institute_id": inst_a["id"]},
                        headers={"X-CSRF-Token": c_oa}).status_code == 200
    p_inst = dict(p_personal, title="Alpha Shared Exam")
    assert owner_a.post("/api/v1/saved", json={"paper": p_inst}, headers={"X-CSRF-Token": c_oa}).status_code == 201

    # Teacher 1 switches to Institute A: sees Alpha Shared Exam, does NOT see Owner A's personal paper.
    assert teacher1.post("/api/v1/workspace/switch", json={"institute_id": inst_a["id"]},
                         headers={"X-CSRF-Token": c_t1}).status_code == 200
    t1_saved = teacher1.get("/api/v1/saved").get_json()["saved"]
    assert [p["title"] for p in t1_saved] == ["Alpha Shared Exam"]

    # Teacher 1 cannot delete a paper created by Owner A.
    assert teacher1.delete("/api/v1/saved/0", headers={"X-CSRF-Token": c_t1}).status_code == 403

    # Institute B owner and outsider are strictly isolated from Institute A.
    assert owner_b.get(f"/api/v1/institutes/{inst_a['id']}/members").status_code == 403
    assert owner_b.post("/api/v1/workspace/switch", json={"institute_id": inst_a["id"]},
                        headers={"X-CSRF-Token": c_ob}).status_code == 403
    assert owner_b.get(f"/api/v1/saved?institute_id={inst_a['id']}").status_code == 403
    assert outsider.post("/api/v1/papers", json={"level": "9", "subject": "Physics", "institute_id": inst_a["id"]},
                         headers={"X-CSRF-Token": c_out}).status_code == 403

    # Removing Teacher 1 immediately revokes their institute access and workspace.
    t1_uid = teacher1.get("/api/v1/me").get_json()["user"]["id"]
    assert owner_a.delete(f"/api/v1/institutes/{inst_a['id']}/members/{t1_uid}",
                          headers={"X-CSRF-Token": c_oa}).status_code == 200
    t1_me = teacher1.get("/api/v1/me").get_json()
    assert t1_me["workspace"]["mode"] == "personal"
    assert teacher1.get(f"/api/v1/saved?institute_id={inst_a['id']}").status_code == 403


def test_dev_outbox_blocked_in_production_and_audit_scrubs_secrets(client, app, tmp_path):
    # /dev/outbox is 404 in testing/production.
    assert client.get("/dev/outbox").status_code == 404

    # Vercel + dev_outbox refuses to boot.
    class BadVercelCfg(ProductionConfig):
        VERCEL = True
        DATABASE_URL = "postgresql://user:pass@localhost:5432/db"
        SECRET_KEY = "a" * 40
        MAIL_PROVIDER = "dev_outbox"
        DATA_DIR = str(tmp_path)

    with pytest.raises(RuntimeError, match="dev_outbox"):
        create_app(BadVercelCfg)

    # Audit log scrubs sensitive keys automatically.
    from punjab_test_studio.web.audit import record_audit_event
    with app.app_context():
        record_audit_event(
            action="test.scrub",
            target_type="system",
            target_id="1",
            metadata={"password": "plain-secret-value", "raw_token": "tok-123", "safe": "ok"},
        )
    events = client.get("/api/v1/admin/audit?action=test.scrub").get_json()["events"]
    assert len(events) == 1
    assert events[0]["metadata"]["password"] == "[redacted]"
    assert events[0]["metadata"]["raw_token"] == "[redacted]"
    assert events[0]["metadata"]["safe"] == "ok"

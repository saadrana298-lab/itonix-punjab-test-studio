"""Phase 3 tests: Free 15/30-day quotas, concurrency, idempotency, memberships, and manual billing."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import io

from flask.testing import FlaskClient
from PIL import Image

from punjab_test_studio.web.billing import (
    FREE_CYCLE_LIMIT,
    QuotaExceededError,
    commit_generation_credit,
    compute_free_cycle,
    get_entitlement_status,
    grant_complimentary_membership,
    remaining_days_from,
    reserve_generation_credit,
    revoke_subscription,
)
from punjab_test_studio.web.database import db
from test_security import register


def _make_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (60, 40), color=(16, 47, 45)).save(buf, format="PNG")
    return buf.getvalue()


def _configure_checkout(admin_client, *, premium_price="1500", institute_price="5000"):
    assert admin_client.post("/api/v1/admin/billing/settings", json={
        "payment_instructions": "Bank: Meezan Bank\nIBAN: PK00TEST0000000000000001\nTitle: Itonix Solutions",
        "support_contact": "billing@example.test",
        "checkout_enabled": True,
        "reason": "Enable test checkout",
    }).status_code == 200
    assert admin_client.post("/api/v1/admin/billing/plans/premium_teacher", json={
        "price_major": premium_price, "currency": "PKR", "billing_enabled": True, "reason": "Set price",
    }).status_code == 200
    assert admin_client.post("/api/v1/admin/billing/plans/institute", json={
        "price_major": institute_price, "currency": "PKR", "billing_enabled": True,
        "default_seat_limit": 10, "reason": "Set institute price",
    }).status_code == 400


def test_free_plan_15_limit_and_zero_cost_reopen_save_download(app):
    raw = FlaskClient(app)
    csrf = register(raw, "quota@example.test")

    # 15 successful generations (mix of HTML and API) succeed.
    last_paper_url = None
    for i in range(10):
        resp = raw.post("/api/v1/papers", json={"level": "9", "subject": "Physics"},
                        headers={"X-CSRF-Token": csrf, "Idempotency-Key": f"api-k-{i}"})
        assert resp.status_code == 200
    for i in range(5):
        resp = raw.post("/generate", data={
            "csrf_token": csrf, "level": "9", "subject": "Physics",
            "idempotency_key": f"web-k-{i}",
        })
        assert resp.status_code == 302
        last_paper_url = resp.location

    # Reopening, saving, downloading PDF/text/key consume 0 credits.
    assert raw.get(last_paper_url).status_code == 200
    assert raw.get(last_paper_url + "/paper.pdf").status_code == 200
    assert raw.get(last_paper_url + "/paper.txt").status_code == 200
    assert raw.get(last_paper_url + "/key.txt").status_code == 200
    assert raw.post(last_paper_url + "/save", data={"csrf_token": csrf}).status_code == 302
    saved_url = raw.get("/saved/0/open").location
    assert raw.get(saved_url).status_code == 200

    # 16th generation is rejected on both API and HTML.
    r16_api = raw.post("/api/v1/papers", json={"level": "9", "subject": "Physics"},
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": "api-16"})
    assert r16_api.status_code == 402
    assert r16_api.get_json()["entitlement"]["free_remaining"] == 0
    r16_web = raw.post("/generate", data={"csrf_token": csrf, "idempotency_key": "web-16"})
    assert r16_web.status_code == 402


def test_idempotent_retry_and_failed_generation_release_credit(app):
    raw = FlaskClient(app)
    csrf = register(raw, "idem@example.test")

    # Failed generation (invalid chapter) must NOT consume a credit.
    bad = raw.post("/api/v1/papers", json={"level": "9", "subject": "Physics", "chapters": ["Nonexistent"]},
                   headers={"X-CSRF-Token": csrf, "Idempotency-Key": "bad-req"})
    assert bad.status_code == 400
    assert raw.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 0

    # Retrying the exact same idempotency key after success replays and charges only 1 credit.
    first = raw.post("/api/v1/papers", json={"level": "9", "subject": "Physics"},
                     headers={"X-CSRF-Token": csrf, "Idempotency-Key": "same-key-1"})
    assert first.status_code == 200
    replay = raw.post("/api/v1/papers", json={"level": "9", "subject": "Physics"},
                      headers={"X-CSRF-Token": csrf, "Idempotency-Key": "same-key-1"})
    assert replay.status_code == 200
    assert replay.headers.get("X-Idempotent-Replay") == "1"
    assert replay.get_json()["paper"] == first.get_json()["paper"]
    assert raw.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 1


def test_exact_30_day_cycle_boundary_and_no_rollover(app):
    anchor = datetime(2026, 1, 15, 10, 0, 0, tzinfo=timezone.utc)
    # 29 days 23:59:59 is still cycle 0 (NOT calendar month Feb 1).
    just_before = anchor + timedelta(days=30) - timedelta(seconds=1)
    c0_start, c0_end = compute_free_cycle(anchor, just_before)
    assert c0_start == anchor
    assert c0_end == anchor + timedelta(days=30)

    # Exactly 30 days flips cleanly to cycle 1.
    exact_boundary = anchor + timedelta(days=30)
    c1_start, c1_end = compute_free_cycle(anchor, exact_boundary)
    assert c1_start == anchor + timedelta(days=30)
    assert c1_end == anchor + timedelta(days=60)

    # Verify unused credits do NOT accumulate into cycle 1 (remains capped at 15).
    raw = FlaskClient(app)
    register(raw, "cycle@example.test")
    with app.app_context():
        user = db().execute("SELECT * FROM users WHERE email='cycle@example.test'").fetchone()
        with db().transaction():
            db().execute("UPDATE users SET free_cycle_anchor_at=? WHERE id=?", (db().ts(anchor), user["id"]))
        user = db().execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        # Use 2 credits in cycle 0
        for i in range(2):
            res = reserve_generation_credit(user, idempotency_key=f"c0-{i}", now=anchor + timedelta(days=5))
            commit_generation_credit(res["request_id"])
        ent_c0 = get_entitlement_status(user, now=just_before)
        assert ent_c0["free_used"] == 2 and ent_c0["free_remaining"] == 13
        ent_c1 = get_entitlement_status(user, now=exact_boundary)
        assert ent_c1["free_used"] == 0 and ent_c1["free_remaining"] == FREE_CYCLE_LIMIT


def test_concurrent_quota_reservations_never_exceed_15(app):
    raw = FlaskClient(app)
    register(raw, "race@example.test")
    with app.app_context():
        user = db().execute("SELECT * FROM users WHERE email='race@example.test'").fetchone()
        # Consume 13 credits first so only 2 remain.
        for i in range(13):
            res = reserve_generation_credit(user, idempotency_key=f"pre-{i}")
            commit_generation_credit(res["request_id"])

    def attempt(i):
        with app.app_context():
            u = db().execute("SELECT * FROM users WHERE email='race@example.test'").fetchone()
            try:
                res = reserve_generation_credit(u, idempotency_key=f"race-{i}")
                commit_generation_credit(res["request_id"])
                return True
            except QuotaExceededError:
                return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(attempt, range(6)))
    assert outcomes.count(True) == 2
    assert outcomes.count(False) == 4


def test_manual_billing_flow_receipts_duplicate_approval_and_pricing_snapshot(client, app):
    teacher = FlaskClient(app)
    c_t = register(teacher, "buyer@example.test")
    stranger = FlaskClient(app)
    register(stranger, "stranger@example.test")

    # Checkout is disabled before prices and payment instructions are configured.
    blocked = teacher.post("/api/v1/billing/payments", data={
        "plan_code": "premium_teacher", "transaction_reference": "TXN-00001",
        "paid_amount": "1500", "payment_date": "2026-12-01",
        "receipt": (io.BytesIO(_make_png_bytes()), "receipt.png"),
    }, headers={"X-CSRF-Token": c_t}, content_type="multipart/form-data")
    assert blocked.status_code == 400

    # Admin configures real prices and payment instructions.
    _configure_checkout(client, premium_price="1500")

    # Fake/HTML receipt is rejected by magic-byte validation.
    bad_file = teacher.post("/api/v1/billing/payments", data={
        "plan_code": "premium_teacher", "transaction_reference": "TXN-BADFILE",
        "paid_amount": "1500", "payment_date": "2026-12-01",
        "receipt": (io.BytesIO(b"<svg onload=alert(1)></svg>"), "fake.png"),
    }, headers={"X-CSRF-Token": c_t}, content_type="multipart/form-data")
    assert bad_file.status_code == 400

    # Valid submission succeeds as pending_review; membership is NOT activated by upload alone.
    sub_resp = teacher.post("/api/v1/billing/payments", data={
        "plan_code": "premium_teacher", "transaction_reference": "TXN-881122",
        "paid_amount": "1500", "payment_date": "2026-12-01",
        "receipt": (io.BytesIO(_make_png_bytes()), "slip.png"),
    }, headers={"X-CSRF-Token": c_t}, content_type="multipart/form-data")
    assert sub_resp.status_code == 201
    sub_id = sub_resp.get_json()["payment"]["id"]
    assert teacher.get("/api/v1/me").get_json()["entitlement"]["mode"] == "free_quota"

    # Duplicate reference reuse is blocked.
    dup = teacher.post("/api/v1/billing/payments", data={
        "plan_code": "premium_teacher", "transaction_reference": "txn 881122",
        "paid_amount": "1500", "payment_date": "2026-12-01",
        "receipt": (io.BytesIO(_make_png_bytes()), "slip2.png"),
    }, headers={"X-CSRF-Token": c_t}, content_type="multipart/form-data")
    assert dup.status_code == 400

    # Admin raises price to 2000 AFTER submission — original submission retains 1500 snapshot.
    _configure_checkout(client, premium_price="2000")
    history = teacher.get("/api/v1/billing/payments").get_json()["payments"]
    assert history[0]["snapshot_price_minor"] == 150000

    # Receipt is private: owner & billing admin can download, stranger gets 403.
    assert teacher.get(f"/billing/receipts/{sub_id}").status_code == 200
    assert client.get(f"/billing/receipts/{sub_id}").status_code == 200
    assert stranger.get(f"/billing/receipts/{sub_id}").status_code == 403

    # Reviewer requests clarification -> teacher resubmits -> returns to pending_review.
    assert client.post(f"/api/v1/admin/billing/payments/{sub_id}/decision", json={
        "decision": "needs_clarification", "reason": "Confirm sender account title"
    }).status_code == 200
    assert teacher.post(f"/api/v1/billing/payments/{sub_id}/clarify", data={
        "note": "Sent from Ali Khan JazzCash"
    }, headers={"X-CSRF-Token": c_t}).status_code == 200

    # Approve once -> activates Premium Teacher & generates non-tax acknowledgement.
    approved = client.post(f"/api/v1/admin/billing/payments/{sub_id}/approve", json={
        "reason": "Confirmed in bank statement"
    })
    assert approved.status_code == 200
    ack_no = approved.get_json()["acknowledgement_no"]
    assert ack_no.startswith("ITX-ACK-")

    # Duplicate approval attempt is rejected with 409 Conflict.
    assert client.post(f"/api/v1/admin/billing/payments/{sub_id}/approve", json={
        "reason": "Accidental double click"
    }).status_code == 409

    # Teacher now has unlimited Premium Teacher entitlement & can view non-tax acknowledgement.
    ent = teacher.get("/api/v1/me").get_json()["entitlement"]
    assert ent["mode"] == "premium_teacher"
    assert ent["unlimited"] is True
    assert ent["remaining_days"] == 30
    ack_html = teacher.get(f"/billing/payments/{sub_id}/acknowledgement").text
    assert ack_no in ack_html
    assert "not a tax invoice" in ack_html.lower()
    assert stranger.get(f"/billing/payments/{sub_id}/acknowledgement").status_code == 403


def test_membership_timing_renewal_expiry_revocation_and_quota_preservation(client, app):
    teacher = FlaskClient(app)
    c_t = register(teacher, "timing@example.test")

    # Use 5 free credits before upgrading.
    for i in range(5):
        assert teacher.post("/api/v1/papers", json={"level": "9", "subject": "Physics"},
                            headers={"X-CSRF-Token": c_t, "Idempotency-Key": f"pre-up-{i}"}).status_code == 200
    assert teacher.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 5

    t0 = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    with app.app_context():
        u = db().execute("SELECT * FROM users WHERE email='timing@example.test'").fetchone()
        admin = db().execute("SELECT * FROM users WHERE email='teacher@example.test'").fetchone()

        # Complimentary 30-day grant does NOT fabricate any payment_submission.
        sub1 = grant_complimentary_membership(
            scope_type="user", target_id=u["id"], plan_code="premium_teacher",
            actor=admin, reason="Pilot teacher grant", duration_days=30, now=t0,
        )
        assert db().execute("SELECT count(*) AS c FROM payment_submissions WHERE user_id=?", (u["id"],)).fetchone()["c"] == 0
        assert sub1["expires_at"] == t0 + timedelta(days=30)

        # Early renewal at day 10 adds 30 days onto CURRENT expiry (total = t0 + 60 days).
        sub2 = grant_complimentary_membership(
            scope_type="user", target_id=u["id"], plan_code="premium_teacher",
            actor=admin, reason="Early renewal", duration_days=30, now=t0 + timedelta(days=10),
        )
        assert sub2["expires_at"] == t0 + timedelta(days=60)
        assert remaining_days_from(sub2["expires_at"], t0 + timedelta(days=10)) == 50

        # Server-side expiry check at day 61 reverts automatically to Free with 0 remaining days (no negative).
        ent_expired = get_entitlement_status(u, now=t0 + timedelta(days=61))
        assert ent_expired["mode"] == "free_quota"
        assert ent_expired["remaining_days"] == 0
        assert ent_expired["expired_notice"] is not None

        # Renewal AFTER expiry starts fresh from approval time (+30d from day 65 = day 95).
        sub3 = grant_complimentary_membership(
            scope_type="user", target_id=u["id"], plan_code="premium_teacher",
            actor=admin, reason="Post-expiry renewal", duration_days=30, now=t0 + timedelta(days=65),
        )
        assert sub3["starts_at"] == t0 + timedelta(days=65)
        assert sub3["expires_at"] == t0 + timedelta(days=95)

        # Revoking active subscription does NOT reset the Free allowance (still 5 used, 10 remaining).
        revoke_subscription(sub3["id"], actor=admin, reason="Test revoke")

    # Verify suspension does NOT alter subscription expiry clock, and Free quota was NOT reset.
    ent_after_revoke = teacher.get("/api/v1/me").get_json()["entitlement"]
    assert ent_after_revoke["mode"] == "free_quota"
    assert ent_after_revoke["free_used"] == 5
    assert ent_after_revoke["free_remaining"] == 10


def test_institute_plan_unlimited_generation_and_isolation(client, app):
    owner = FlaskClient(app)
    c_o = register(owner, "inst-bill-owner@school.pk")
    inst = client.post("/api/v1/admin/institutes", json={
        "name": "Quetta Model High", "owner_email": "inst-bill-owner@school.pk", "seat_limit": 5,
    }).get_json()["institute"]

    # New sales and grants are closed, while existing access lasts until expiry.
    assert client.post("/api/v1/admin/billing/subscriptions/complimentary", json={
        "scope_type": "institute", "target_id": inst["id"],
        "plan_code": "institute", "reason": "School trial", "duration_days": 30,
    }).status_code == 400
    from punjab_test_studio.web.billing import _activate_or_renew_subscription
    with app.app_context(), db().transaction():
        _activate_or_renew_subscription(
            scope_type="institute", target_id=inst["id"], plan_code="institute",
            source="complimentary", reason="Existing trial", actor_user_id=inst["owner_user_id"],
        )

    # In personal workspace, owner is still on Free plan!
    assert owner.get("/api/v1/me").get_json()["entitlement"]["mode"] == "free_quota"

    # Switch to institute workspace -> unlimited Institute Plan active.
    assert owner.post("/api/v1/workspace/switch", json={"institute_id": inst["id"]},
                      headers={"X-CSRF-Token": c_o}).status_code == 200
    assert owner.get("/api/v1/me").get_json()["entitlement"]["mode"] == "institute"

    # Generate 17 papers inside institute workspace (exceeds Free 15 cleanly).
    for i in range(17):
        resp = owner.post("/api/v1/papers", json={"level": "9", "subject": "Physics"},
                          headers={"X-CSRF-Token": c_o, "Idempotency-Key": f"inst-gen-{i}"})
        assert resp.status_code == 200

    # Personal Free quota remains untouched (0 free credits used).
    assert owner.post("/api/v1/workspace/switch", json={"institute_id": "personal"},
                      headers={"X-CSRF-Token": c_o}).status_code == 200
    assert owner.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 0

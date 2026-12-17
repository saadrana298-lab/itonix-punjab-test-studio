"""Phase 2 QA: Parameterized functional combinations, boundary limits, and credit-policy tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import io

from flask.testing import FlaskClient
from PIL import Image
import pytest

from punjab_test_studio.core.catalog import chapters_of, subjects_of
from punjab_test_studio.core.constants import LEVEL_ORDER
from punjab_test_studio.web.billing import (
    FREE_CYCLE_LIMIT,
    INSTITUTE_PLAN_CODE,
    PREMIUM_PLAN_CODE,
    approve_payment_submission,
    get_entitlement_status,
    reject_or_clarify_payment,
    resubmit_payment_clarification,
    submit_manual_payment,
    update_billing_settings,
    update_plan_config,
)
from punjab_test_studio.web.database import db
from punjab_test_studio.web.institutes import create_institute, invite_institute_member
from punjab_test_studio.web.time_utils import parse_utc, utc_now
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


# 1. All 9 supported levels + mediums (English, Urdu, Bilingual) + specific chapters via Web API.
@pytest.mark.parametrize("level", LEVEL_ORDER)
@pytest.mark.parametrize("medium", ["English Medium", "Urdu Medium", "Bilingual"])
def test_api_all_levels_and_mediums_with_chapters(app, level, medium):
    c = FlaskClient(app)
    csrf = register(c, f"lvl-{level}-{medium[:2].lower()}@example.test")
    subj = subjects_of(level)[0]
    chs = chapters_of(level, subj)[:2]
    resp = c.post(
        "/api/v1/papers",
        json={
            "level": level,
            "subject": subj,
            "chapters": chs,
            "medium": medium,
            "mcq_count": 2,
            "short_count": 1,
            "long_count": 1,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    data = resp.get_json()
    assert data["paper"]["cls"] == level
    assert data["paper"]["subject"] == subj
    assert data["paper"]["medium"] == medium
    assert data["paper"]["chapters"] == chs
    assert data["paper"]["marks"] == 2 * 1 + 1 * 2 + 1 * 5


# 2. MCQ-only, short-only, long-only, and mixed papers + minimum & maximum boundaries.
@pytest.mark.parametrize(
    "label,mcq,short,long_,time_m,passing,expected_marks",
    [
        ("mcq_only_min", 1, 0, 0, 1, 1, 1),
        ("short_only_min", 0, 1, 0, 10, 40, 2),
        ("long_only_min", 0, 0, 1, 15, 50, 5),
        ("mixed_standard", 5, 4, 2, 90, 40, 23),
        ("max_boundaries", 100, 100, 40, 600, 100, 500),
    ],
)
def test_paper_composition_and_min_max_boundaries(app, label, mcq, short, long_, time_m, passing, expected_marks):
    c = FlaskClient(app)
    csrf = register(c, f"comp-{label}@example.test")
    resp = c.post(
        "/api/v1/papers",
        json={
            "level": "10",
            "subject": "Physics",
            "mcq_count": mcq,
            "short_count": short,
            "long_count": long_,
            "time_allowed": time_m,
            "passing": passing,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    paper = resp.get_json()["paper"]
    assert (len(paper["mcqs"]), len(paper["shorts"]), len(paper["longs"])) == (mcq, short, long_)
    assert paper["marks"] == expected_marks
    assert paper["time"] == time_m
    assert paper["passing"] == passing


# 3. Zero, negative, over-max, and malformed inputs -> 400 with ZERO credits consumed!
@pytest.mark.parametrize(
    "payload",
    [
        {"level": "10", "subject": "Physics", "mcq_count": 0, "short_count": 0, "long_count": 0},
        {"level": "10", "subject": "Physics", "mcq_count": -1, "short_count": 2, "long_count": 0},
        {"level": "10", "subject": "Physics", "mcq_count": 101, "short_count": 0, "long_count": 0},
        {"level": "10", "subject": "Physics", "mcq_count": 0, "short_count": 101, "long_count": 0},
        {"level": "10", "subject": "Physics", "mcq_count": 0, "short_count": 0, "long_count": 41},
        {"level": "10", "subject": "Physics", "mcq_count": 1, "short_count": 3, "attempt_short": 4},
        {"level": "10", "subject": "Physics", "mcq_count": 1, "short_count": 3, "attempt_short": 0},
        {"level": "10", "subject": "Physics", "mcq_count": 1, "time_allowed": 0},
        {"level": "10", "subject": "Physics", "mcq_count": 1, "time_allowed": 601},
        {"level": "10", "subject": "Physics", "mcq_count": 1, "passing": 0},
        {"level": "10", "subject": "Physics", "mcq_count": 1, "passing": 101},
        {"level": "10", "subject": "Physics", "mcq_count": 1, "version_count": 0},
        {"level": "10", "subject": "Physics", "mcq_count": 1, "version_count": 4},
        {"level": "10", "subject": "Physics", "mcq_count": 1.5},
        {"level": "10", "subject": "Physics", "mcq_count": True},
        {"level": "10", "subject": "Physics", "mcq_count": "NaN"},
        {"level": "99", "subject": "Physics", "mcq_count": 1},
        {"level": "10", "subject": "Astrology", "mcq_count": 1},
        {"level": "10", "subject": "Physics", "school": "X" * 161, "mcq_count": 1},
        {"level": "10", "subject": "Physics", "title": "Y" * 161, "mcq_count": 1},
        {"level": "10", "subject": "Physics", "generation_mode": "unknown_mode", "mcq_count": 1},
    ],
)
def test_invalid_boundaries_reject_with_400_and_zero_credits(app, payload):
    c = FlaskClient(app)
    csrf = register(c, "bounds@example.test")
    resp = c.post("/api/v1/papers", json=payload, headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 400, (payload, resp.status_code, resp.get_data(as_text=True))
    assert c.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 0


# 4. A/B/C versions, attempt-any, edits, reorder, replace, repeat downloads -> exact credit accounting!
def test_versions_edits_reorders_replacements_and_repeat_downloads_credit_policy(app):
    c = FlaskClient(app)
    csrf = register(c, "lifecycle@example.test")

    # Generate 3 versions (A/B/C) with Attempt any 3 of 5 shorts -> consumes exactly 3 credits.
    gen = c.post(
        "/api/v1/papers",
        json={
            "level": "10",
            "subject": "Physics",
            "mcq_count": 4,
            "mcq_marks": 1,
            "short_count": 5,
            "attempt_short": 3,
            "short_marks": 2,
            "long_count": 2,
            "attempt_long": 1,
            "long_marks": 5,
            "version_count": 3,
            "show_marking_table": True,
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "ver-abc-key"},
    )
    assert gen.status_code == 200
    body = gen.get_json()
    assert len(body["versions"]) == 3
    assert [v["version_label"] for v in body["versions"]] == ["A", "B", "C"]
    # Marks: 4*1 + 3*2 + 1*5 = 15 (attempt-any formula!)
    for v in body["versions"]:
        assert v["paper"]["marks"] == 15
        for mcq in v["paper"]["mcqs"]:
            assert mcq["answer"] in mcq["options"]
            assert mcq["answer"] in v["answer_key"]
    assert c.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 3

    # Duplicate idempotency replay returns same set and charges 0 extra credits!
    replay = c.post(
        "/api/v1/papers",
        json={"level": "10", "subject": "Physics", "mcq_count": 4, "version_count": 3},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "ver-abc-key"},
    )
    assert replay.status_code == 200
    assert replay.headers.get("X-Idempotent-Replay") == "1"
    assert c.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 3

    # Edit wording, reorder, replace question, reopen, and repeat downloads -> ALL consume 0 credits!
    pub_id = body["versions"][0]["public_id"]
    p_before = body["versions"][0]["paper"]
    edited = c.patch(
        f"/api/v1/documents/{pub_id}",
        json={
            "expected_revision": 1,
            "title": "Edited Monthly Test",
            "shorts": [{"text": f"Edited S{i + 1}", "marks": 2} for i in range(len(p_before["shorts"]))],
            "short_order": [1, 0, 2, 3, 4],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert edited.status_code == 200
    assert edited.get_json()["paper"]["shorts"][0] == "Edited S2"

    rep = c.post(
        f"/api/v1/documents/{pub_id}/replace",
        json={"expected_revision": 2, "kind": "mcq", "index": 0},
        headers={"X-CSRF-Token": csrf},
    )
    assert rep.status_code == 200

    for suffix in ("", "/paper.pdf", "/paper.txt", "/key.txt"):
        for _ in range(2):
            dl = c.get(f"/paper/{pub_id}{suffix}")
            assert dl.status_code == 200
    assert c.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 3


# 5. Free plan exact boundary at 14, 15, 16 + 30-day reset + concurrent race near quota.
def test_free_plan_14_15_16_boundary_reset_and_concurrency(app):
    c = FlaskClient(app)
    csrf = register(c, "free15@example.test")

    for i in range(1, 15):
        r = c.post(
            "/api/v1/papers",
            json={"level": "9", "subject": "Mathematics", "mcq_count": 1, "short_count": 0, "long_count": 0},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": f"f-{i}"},
        )
        assert r.status_code == 200
    ent14 = c.get("/api/v1/me").get_json()["entitlement"]
    assert ent14["free_used"] == 14
    assert ent14["free_remaining"] == 1

    # Concurrent race for the final 15th slot: 4 threads fire at once -> strictly 1 succeeds (200) and 3 fail (402).
    sess_val = c.get_cookie("session").value

    def _fire(idx):
        tc = FlaskClient(app)
        tc.set_cookie("session", sess_val)
        res = tc.post(
            "/api/v1/papers",
            json={"level": "9", "subject": "Mathematics", "mcq_count": 1, "short_count": 0, "long_count": 0},
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": f"race-{idx}"},
        )
        return res.status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = sorted(pool.map(_fire, range(4)))
    assert statuses == [200, 402, 402, 402]

    ent15 = c.get("/api/v1/me").get_json()["entitlement"]
    assert ent15["free_used"] == FREE_CYCLE_LIMIT
    assert ent15["free_remaining"] == 0

    # Explicit 16th paper attempt -> rejected 402.
    r16 = c.post(
        "/api/v1/papers",
        json={"level": "9", "subject": "Mathematics", "mcq_count": 1, "short_count": 0, "long_count": 0},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "f-16"},
    )
    assert r16.status_code == 402

    # Exact 30-day rolling cycle reset check: at +29d23h still 0 remaining; at +30d0s resets to 15!
    user = _user_by_email(app, "free15@example.test")
    anchor = parse_utc(user["free_cycle_anchor_at"])
    with app.app_context():
        before_reset = get_entitlement_status(user, now=anchor + timedelta(days=30) - timedelta(seconds=1))
        at_reset = get_entitlement_status(user, now=anchor + timedelta(days=30))
    assert before_reset["free_remaining"] == 0
    assert at_reset["free_remaining"] == FREE_CYCLE_LIMIT
    assert at_reset["free_used"] == 0


# 6. Manual payment lifecycle (reject, clarify, approve, duplicate approval 409), Premium expiry, and Institute seats.
def test_manual_billing_premium_expiry_and_institute_seats(app):
    admin_c = FlaskClient(app)
    register(admin_c, "qa-admin@example.test")
    admin = _promote_super_admin(app, "qa-admin@example.test")

    teacher_c = FlaskClient(app)
    register(teacher_c, "qa-teacher@example.test")
    teacher = _user_by_email(app, "qa-teacher@example.test")

    with app.app_context():
        update_billing_settings(
            payment_instructions="Bank: Test Bank IBAN PK00TEST",
            support_contact="billing@example.test",
            checkout_enabled=True,
            actor=admin,
        )
        update_plan_config(
            code=PREMIUM_PLAN_CODE,
            price_major="1500",
            currency="PKR",
            billing_enabled=True,
            default_seat_limit=None,
            actor=admin,
        )
        update_plan_config(
            code=INSTITUTE_PLAN_CODE,
            price_major="12000",
            currency="PKR",
            billing_enabled=True,
            default_seat_limit=2,
            actor=admin,
        )

        # Reject path.
        p_rej = submit_manual_payment(
            user=teacher, plan_code=PREMIUM_PLAN_CODE, transaction_reference="TXN-REJ-1001",
            paid_amount_major="1500", payment_date_str=utc_now().date().isoformat(),
            receipt_bytes=_png_bytes(), receipt_filename="rej.png",
        )
        reject_or_clarify_payment(p_rej["id"], decision="rejected", reviewer=admin, reason="Receipt unreadable")
        assert get_entitlement_status(teacher)["mode"] == "free_quota"

        # Clarification -> resubmit -> approve -> duplicate approval rejected!
        p_ok = submit_manual_payment(
            user=teacher, plan_code=PREMIUM_PLAN_CODE, transaction_reference="TXN-OK-1002",
            paid_amount_major="1500", payment_date_str=utc_now().date().isoformat(),
            receipt_bytes=_png_bytes(), receipt_filename="ok.png",
        )
        reject_or_clarify_payment(p_ok["id"], decision="needs_clarification", reviewer=admin, reason="Confirm sender name")
        resubmit_payment_clarification(p_ok["id"], user=teacher, note="Sent from Teacher Account")
        t0 = utc_now()
        approve_payment_submission(p_ok["id"], reviewer=admin, reason="Matched bank ledger", now=t0)

        # Duplicate approval raises DuplicateApprovalError.
        from punjab_test_studio.web.billing import DuplicateApprovalError
        with pytest.raises(DuplicateApprovalError):
            approve_payment_submission(p_ok["id"], reviewer=admin, reason="Accidental double-click", now=t0)

        # Active at +29d, automatically reverts to Free at +30d!
        assert get_entitlement_status(teacher, now=t0 + timedelta(days=29))["mode"] == "premium_teacher"
        assert get_entitlement_status(teacher, now=t0 + timedelta(days=30, seconds=1))["mode"] == "free_quota"

        # Institute seat limit enforcement (owner = seat 1, teacher1 = seat 2, teacher2 rejected!).
        inst = create_institute(name="Seat Test College", owner_user_id=teacher["id"], seat_limit=2, actor_user_id=admin["id"])
        invite_institute_member(
            institute_id=inst["id"], email="seat2@example.test", name="Seat Two", role="teacher", actor_user_id=teacher["id"]
        )
        with pytest.raises(ValueError, match="seat limit"):
            invite_institute_member(
                institute_id=inst["id"], email="seat3@example.test", name="Seat Three", role="teacher", actor_user_id=teacher["id"]
            )


# 7. HTML /generate under CURRENT_TEXTBOOKS_ONLY=True and saved-pattern chapter mismatch handling.
def test_html_generate_current_policy_and_pattern_chapter_mismatch(app):
    c = FlaskClient(app)
    csrf = register(c, "html-qa@example.test")

    # A mismatched pattern must never discard Class 9 Math chapters and generate a full Physics paper.
    p_res = c.post(
        "/api/v1/patterns",
        json={
            "name": "Phy 10 Quick",
            "level": "10",
            "subject": "Physics",
            "sections": [{"kind": "mcq", "print_count": 2, "attempt_count": 2, "marks_each": 1}],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert p_res.status_code == 201
    pat_id = p_res.get_json()["pattern"]["id"]
    math_ch = chapters_of("9", "Mathematics")[0]
    gen = c.post(
        "/generate",
        data={
            "csrf_token": csrf,
            "pattern_id": str(pat_id),
            "level": "9",
            "subject": "Mathematics",
            "chapters": [math_ch],
        },
    )
    assert gen.status_code == 400
    assert c.get("/api/v1/me").json["entitlement"]["free_used"] == 0

    # Now enable CURRENT_TEXTBOOKS_ONLY -> HTML /generate must reject legacy_practice (400) and report shortage (422) at 0 credits!
    app.config["CURRENT_TEXTBOOKS_ONLY"] = True
    used_before = c.get("/api/v1/me").get_json()["entitlement"]["free_used"]
    r_leg = c.post("/generate", data={"csrf_token": csrf, "generation_mode": "legacy_practice"})
    assert r_leg.status_code == 400
    r_short = c.post("/generate", data={"csrf_token": csrf, "generation_mode": "reviewed_only", "level": "10", "subject": "Physics"})
    assert r_short.status_code == 422
    html = r_short.get_data(as_text=True)
    assert "No credit was charged" in html
    assert "data-back" in html
    assert "onclick=" not in html
    assert c.get("/api/v1/me").get_json()["entitlement"]["free_used"] == used_before

"""Phase 8 release-hardening regression tests for independent security & reliability audit fixes."""

import io
from pathlib import Path

from PIL import Image
import pymupdf
import pytest

from punjab_test_studio.core.catalog import chapters_of
from punjab_test_studio.web.billing import (
    INSTITUTE_PLAN_CODE,
    PREMIUM_PLAN_CODE,
    grant_complimentary_membership,
    update_billing_settings,
    update_plan_config,
)
from punjab_test_studio.web.database import db
from punjab_test_studio.web.institutes import create_institute, invite_institute_member
from punjab_test_studio.web.papers import replace_draft_question, update_draft_document
from punjab_test_studio.web.pdf_export import paper_pdf
from punjab_test_studio.web.questions_bank import create_structured_question, review_structured_question
from punjab_test_studio.web.versions import generate_paper_set
from test_security import register, token


def _png_bytes(w=64, h=64) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (w, h), (16, 47, 45, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _promote_super_admin(app, email: str) -> dict:
    with app.app_context():
        with db().transaction():
            db().execute("UPDATE users SET platform_role='super_admin' WHERE email=?", (email,))
        return dict(db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone())


def _user_by_email(app, email: str) -> dict:
    with app.app_context():
        return dict(db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone())


def test_retired_institute_plan_rejects_all_seat_requests(app):
    admin_c = app.test_client()
    register(admin_c, "p8admin@example.com")
    admin = _promote_super_admin(app, "p8admin@example.com")

    owner_c = app.test_client()
    register(owner_c, "p8owner@example.com")
    owner = _user_by_email(app, "p8owner@example.com")

    with app.app_context():
        update_billing_settings(
            payment_instructions="Bank transfer to test account.",
            support_contact="billing@example.com",
            checkout_enabled=True,
            actor=admin,
        )
        with pytest.raises(ValueError, match="Only paid plans"):
            update_plan_config(
                code=INSTITUTE_PLAN_CODE,
                price_major="15000",
                currency="PKR",
                billing_enabled=True,
                default_seat_limit=20,
                actor=admin,
            )
        inst = create_institute(
            name="Seat Guard Academy",
            owner_user_id=owner["id"],
            seat_limit=10,
            actor_user_id=admin["id"],
        )

    csrf = token(owner_c)
    # Attempt seat escalation to 50000 -> rejected 400.
    bad = owner_c.post(
        "/api/v1/billing/payments",
        data={
            "plan_code": INSTITUTE_PLAN_CODE,
            "institute_id": str(inst["id"]),
            "requested_seat_limit": "50000",
            "transaction_reference": "REF-SEAT-BAD-001",
            "paid_amount": "15000",
            "payment_date": "2026-04-01",
            "receipt": (io.BytesIO(_png_bytes()), "receipt.png"),
        },
        headers={"X-CSRF-Token": csrf},
        content_type="multipart/form-data",
    )
    assert bad.status_code == 400


    # Ordinary seat requests are also rejected.
    ok = owner_c.post(
        "/api/v1/billing/payments",
        data={
            "plan_code": INSTITUTE_PLAN_CODE,
            "institute_id": str(inst["id"]),
            "requested_seat_limit": "25",
            "transaction_reference": "REF-SEAT-OK-002",
            "paid_amount": "15000",
            "payment_date": "2026-04-01",
            "receipt": (io.BytesIO(_png_bytes()), "receipt.png"),
        },
        headers={"X-CSRF-Token": csrf},
        content_type="multipart/form-data",
    )
    assert ok.status_code == 400
    html = admin_c.get("/admin/billing").get_data(as_text=True)
    assert "Requested seats: 25" not in html


def test_saved_api_strips_client_branding_and_section_rules(app):
    c = app.test_client()
    register(c, "p8free@example.com")
    csrf = token(c)
    gen = c.post(
        "/api/v1/papers",
        json={"level": "10", "subject": "Physics", "mcq_count": 2, "short_count": 1, "long_count": 0},
        headers={"X-CSRF-Token": csrf},
    )
    assert gen.status_code == 200
    paper = gen.get_json()["paper"]
    # Attempt to inject custom branding & forged section_rules on a Free account.
    injected = dict(paper)
    injected["branding"] = {
        "is_custom": True,
        "display_name": "FORGED ACADEMY",
        "footer_text": "Forged Footer",
        "logo_storage_key": "logos/00000000000000000000000000000000.png",
        "watermark_opacity": "not-a-float",
    }
    injected["section_rules"] = {"short": {"compulsory": False, "attempt_count": "<script>x</script>"}}
    resp = c.post("/api/v1/saved", json={"paper": injected}, headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 201
    saved_item = resp.get_json()["saved"][0]
    assert "branding" not in saved_item
    assert "section_rules" not in saved_item


def test_reviewed_only_draft_replacement_never_injects_legacy_questions(app):
    admin_c = app.test_client()
    register(admin_c, "p8rev@example.com")
    admin = _promote_super_admin(app, "p8rev@example.com")
    ch1 = chapters_of("10", "Physics")[0]

    with app.app_context():
        # Seed exactly 2 reviewed short questions in Ch 1.
        for idx in range(2):
            q = create_structured_question(
                payload={
                    "kind": "short",
                    "level": "10",
                    "subject": "Physics",
                    "chapter": ch1,
                    "medium": "English Medium",
                    "textbook_edition": "PTB-2025",
                    "prompt_text": f"Reviewed SHM Short Q#{idx + 1}?",
                },
                actor=admin,
            )
            review_structured_question(q["id"], decision="reviewed", reviewer=admin)

        pattern = {
            "sections": [
                {"kind": "mcq", "print_count": 0, "attempt_count": 0, "marks_each": 1, "compulsory": True},
                {"kind": "short", "print_count": 1, "attempt_count": 1, "marks_each": 2, "compulsory": True},
                {"kind": "long", "print_count": 0, "attempt_count": 0, "marks_each": 5, "compulsory": True},
            ]
        }
        pset = generate_paper_set(
            user=admin,
            level="10",
            subject="Physics",
            chapters=[ch1],
            pattern_def=pattern,
            version_count=1,
            generation_mode="reviewed_only",
            medium="English Medium",
            edition="PTB-2025",
        )
        doc = pset["documents"][0]
        first_text = doc["paper"]["short_items"][0]["text"]
        replaced = replace_draft_question(
            doc["public_id"], user=admin, expected_revision=1, kind="short", index=0
        )
        second_item = replaced["paper"]["short_items"][0]
        assert second_item["text"] != first_text
        assert second_item["provenance"] == "reviewed_bank"
        assert second_item["verified"] is True

        # Generate a 2-question paper with 0 spare reviewed questions -> replacement MUST fail cleanly!
        pattern_two = {
            "sections": [
                {"kind": "mcq", "print_count": 0, "attempt_count": 0, "marks_each": 1, "compulsory": True},
                {"kind": "short", "print_count": 2, "attempt_count": 2, "marks_each": 2, "compulsory": True},
                {"kind": "long", "print_count": 0, "attempt_count": 0, "marks_each": 5, "compulsory": True},
            ]
        }
        pset2 = generate_paper_set(
            user=admin,
            level="10",
            subject="Physics",
            chapters=[ch1],
            pattern_def=pattern_two,
            version_count=1,
            generation_mode="reviewed_only",
            medium="English Medium",
            edition="PTB-2025",
        )
        doc2 = pset2["documents"][0]
        try:
            replace_draft_question(doc2["public_id"], user=admin, expected_revision=1, kind="short", index=0)
            raise AssertionError("Expected ValueError when no alternate reviewed question exists")
        except ValueError as exc:
            assert "reviewed question" in str(exc).lower()


def test_optional_section_draft_edit_syncs_marks_and_blocks_unequal_marks(app):
    c = app.test_client()
    register(c, "p8opt@example.com")
    user = _user_by_email(app, "p8opt@example.com")

    with app.app_context():
        pattern = {
            "sections": [
                {"kind": "mcq", "print_count": 2, "attempt_count": 2, "marks_each": 1, "compulsory": True},
                {"kind": "short", "print_count": 5, "attempt_count": 3, "marks_each": 2, "compulsory": False},
                {"kind": "long", "print_count": 0, "attempt_count": 0, "marks_each": 5, "compulsory": True},
            ]
        }
        pset = generate_paper_set(
            user=user, level="10", subject="Physics", chapters=None, pattern_def=pattern, version_count=1
        )
        doc = pset["documents"][0]
        assert doc["paper"]["marks"] == 8

        # Raising uniform shortMarks from 2 -> 4 updates total to 2*1 + 3*4 = 14 marks!
        updated = update_draft_document(
            doc["public_id"],
            user=user,
            expected_revision=1,
            updates={"shortMarks": 4},
        )
        assert updated["paper"]["shortTotalMarks"] == 12
        assert updated["paper"]["marks"] == 14
        assert updated["paper"]["section_rules"]["short"]["marks_each"] == 4

        # Trying unequal per-question marks on optional section without a marking rule -> ValueError!
        shorts_unequal = [
            {"text": it["text"], "marks": (5 if idx == 0 else 4)}
            for idx, it in enumerate(updated["paper"]["short_items"])
        ]
        try:
            update_draft_document(
                doc["public_id"],
                user=user,
                expected_revision=2,
                updates={"shorts": shorts_unequal},
            )
            raise AssertionError("Expected ValueError for unequal marks on optional section")
        except ValueError as exc:
            assert "unequal" in str(exc).lower()


def test_personal_premium_cannot_edit_unsubscribed_institute_branding(app):
    admin_c = app.test_client()
    register(admin_c, "p8badmin@example.com")
    admin = _promote_super_admin(app, "p8badmin@example.com")

    owner_c = app.test_client()
    register(owner_c, "p8bowner@example.com")
    owner = _user_by_email(app, "p8bowner@example.com")

    with app.app_context():
        grant_complimentary_membership(
            scope_type="user",
            target_id=owner["id"],
            plan_code=PREMIUM_PLAN_CODE,
            duration_days=30,
            actor=admin,
            reason="Personal premium only",
        )
        inst = create_institute(
            name="Unsubscribed Inst",
            owner_user_id=owner["id"],
            seat_limit=5,
            actor_user_id=admin["id"],
        )

    csrf = token(owner_c)
    r_user = owner_c.post("/api/v1/branding", data={"display_name": "Personal Studio"}, headers={"X-CSRF-Token": csrf})
    assert r_user.status_code == 200
    r_inst = owner_c.post(
        "/api/v1/branding",
        data={"display_name": "Hack Inst", "institute_id": str(inst["id"])},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_inst.status_code == 403


def test_removed_institute_invite_token_is_revoked(app):
    owner_c = app.test_client()
    register(owner_c, "p8invowner@example.com")
    owner = _user_by_email(app, "p8invowner@example.com")

    with app.app_context():
        inst = create_institute(
            name="Revoke Invite Inst",
            owner_user_id=owner["id"],
            seat_limit=5,
            actor_user_id=owner["id"],
        )
        app.extensions["mail_outbox"] = []
        invited = invite_institute_member(
            institute_id=inst["id"],
            email="cancelled-teacher@example.com",
            name="Cancelled Teacher",
            role="teacher",
            actor_user_id=owner["id"],
        )
        outbox = app.extensions["mail_outbox"]
        invite_link = outbox[-1]["dev_link"]
        token_val = invite_link.rsplit("/", 1)[-1]

    csrf = token(owner_c)
    rem = owner_c.delete(
        f"/api/v1/institutes/{inst['id']}/members/{invited['user_id']}",
        headers={"X-CSRF-Token": csrf},
    )
    assert rem.status_code == 200

    guest = app.test_client()
    resp = guest.get(f"/accept-invite/{token_val}")
    assert resp.status_code == 400
    with app.app_context():
        u = db().execute("SELECT status FROM users WHERE id=?", (invited["user_id"],)).fetchone()
        assert u["status"] == "invited"


def test_urdu_custom_footer_and_watermark_render_without_garbling(app):
    ch1 = chapters_of("10", "Physics")[0]
    paper = {
        "school": "آئٹونکس ماڈل اسکول",
        "title": "ماہانہ ٹیسٹ",
        "subject": "Physics",
        "cls": "10",
        "clsLabel": "Class 10",
        "board": "BISE Lahore",
        "medium": "English Medium",
        "chapters": [ch1],
        "mcqs": [{"text": "SI unit of force?", "options": ["N", "J", "W", "Pa"], "answer": "N", "marks": 1}],
        "shorts": ["Define SHM."],
        "longs": [],
        "mcqMarks": 1,
        "shortMarks": 2,
        "longMarks": 5,
        "marks": 3,
        "time": 30,
        "passing": 40,
        "show_marking_table": True,
        "branding": {
            "is_custom": True,
            "display_name": "آئٹونکس ماڈل اسکول",
            "footer_text": "جملہ حقوق محفوظ ہیں — آئٹونکس اکیڈمی",
            "watermark_enabled": True,
            "watermark_mode": "text",
            "watermark_text": "آئٹونکس اکیڈمی",
            "watermark_opacity": 0.06,
        },
    }
    pdf_bytes = paper_pdf(paper)
    assert pdf_bytes.startswith(b"%PDF-")
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    fonts = " ".join(f[3] for f in doc[0].get_fonts())
    assert "Noto Nastaliq Urdu" in fonts
    doc.close()


def test_alternate_versions_preserve_chapter_allocations(app):
    admin_c = app.test_client()
    register(admin_c, "p8alt@example.com")
    admin = _promote_super_admin(app, "p8alt@example.com")

    ch1, ch2 = chapters_of("10", "Physics")[:2]
    with app.app_context():
        for i in range(2):
            q = create_structured_question(
                payload={"kind": "short", "level": "10", "subject": "Physics", "chapter": ch1,
                         "medium": "English Medium", "prompt_text": f"Ch1 Q{i + 1}?"},
                actor=admin,
            )
            review_structured_question(q["id"], decision="reviewed", reviewer=admin)
        for i in range(4):
            q = create_structured_question(
                payload={"kind": "short", "level": "10", "subject": "Physics", "chapter": ch2,
                         "medium": "English Medium", "prompt_text": f"Ch2 Q{i + 1}?"},
                actor=admin,
            )
            review_structured_question(q["id"], decision="reviewed", reviewer=admin)

        pattern = {
            "sections": [
                {"kind": "mcq", "print_count": 0, "attempt_count": 0, "marks_each": 1, "compulsory": True},
                {"kind": "short", "print_count": 3, "attempt_count": 3, "marks_each": 2, "compulsory": True,
                 "chapter_allocations": {ch1: 1}},
                {"kind": "long", "print_count": 0, "attempt_count": 0, "marks_each": 5, "compulsory": True},
            ]
        }
        pset = generate_paper_set(
            user=admin, level="10", subject="Physics", chapters=[ch1, ch2],
            pattern_def=pattern, version_count=2, generation_mode="reviewed_only",
            use_alternate_questions=True,
        )
        for doc in pset["documents"]:
            ch1_count = sum(1 for it in doc["paper"]["short_items"] if it.get("chapter") == ch1)
            assert ch1_count == 1
            assert len(doc["paper"]["short_items"]) == 3


def test_clarify_unauthorized_does_not_write_orphan_receipt(app):
    c = app.test_client()
    register(c, "p8orphan@example.com")
    csrf = token(c)
    receipts_dir = Path(app.config["DATA_DIR"]) / "private_receipts"
    before = set(receipts_dir.glob("*")) if receipts_dir.exists() else set()

    resp = c.post(
        "/api/v1/billing/payments/999999/clarify",
        data={"note": "Trying unauthorized clarification", "receipt": (io.BytesIO(_png_bytes()), "leak.png")},
        headers={"X-CSRF-Token": csrf},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 404
    after = set(receipts_dir.glob("*")) if receipts_dir.exists() else set()
    assert after == before

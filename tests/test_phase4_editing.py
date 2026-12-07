"""Phase 4 tests: immutable paper snapshots, draft editing, revisions, optimistic locking, and rate-limited replacements."""

import copy
from flask.testing import FlaskClient
import pymupdf

from punjab_test_studio.core import data as core_data
from punjab_test_studio.web import routes as web_routes
from punjab_test_studio.web.papers import MAX_DRAFT_REPLACEMENTS
from test_security import register, token


def test_persisted_snapshot_survives_bank_changes_and_cache_clear(app, monkeypatch):
    raw = FlaskClient(app)
    csrf = register(raw, "snap@example.test")

    resp = raw.post("/generate", data={
        "csrf_token": csrf, "level": "10", "subject": "Physics",
        "mcq_count": "3", "short_count": "2", "long_count": "1",
    })
    assert resp.status_code == 302
    paper_url = resp.location
    public_id = paper_url.rsplit("/", 1)[-1]

    original = raw.get(f"/api/v1/documents/{public_id}").get_json()["paper"]
    assert len(original["mcqs"]) == 3

    # Mutate global question bank AND clear in-memory route cache.
    mutated_bank = copy.deepcopy(core_data.LEVEL_BANK)
    mutated_bank["10|Physics"] = {
        "mcq": [["COMPLETELY DIFFERENT BANK Q", ["A", "B", "C", "D"], "A"]],
        "short": ["COMPLETELY DIFFERENT SHORT"],
        "long": ["COMPLETELY DIFFERENT LONG"],
    }
    monkeypatch.setattr(core_data, "LEVEL_BANK", mutated_bank)
    web_routes._PAPERS.clear()

    # Reopening loads the exact persisted snapshot unchanged and uses 0 extra credits.
    reopened = raw.get(f"/api/v1/documents/{public_id}").get_json()["paper"]
    assert reopened == original
    assert raw.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 1


def test_draft_editing_marks_sync_modified_provenance_zero_credits_and_student_pdf(app):
    raw = FlaskClient(app)
    csrf = register(raw, "editor@example.test")

    created = raw.post("/api/v1/papers", json={
        "level": "9", "subject": "Physics",
        "mcq_count": 2, "short_count": 2, "long_count": 1,
        "mcq_marks": 1, "short_marks": 2, "long_marks": 5,
    }, headers={"X-CSRF-Token": csrf}).get_json()
    public_id = created["public_id"]
    assert created["status"] == "draft"
    assert created["revision"] == 1
    assert raw.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 1

    # Edit wording, marks, MCQ options & answer, and instructions.
    orig_mcqs = created["paper"]["mcqs"]
    edited_mcqs = [
        {
            "text": "Teacher-edited MCQ: SI unit of force?",
            "options": ["Newton", "Watt", "Joule", "Volt"],
            "answer": "Newton",
            "marks": 2,
        },
        {
            "text": orig_mcqs[1]["text"],
            "options": orig_mcqs[1]["options"],
            "answer": orig_mcqs[1]["answer"],
            "marks": 1,
        },
    ]
    patched = raw.patch(f"/api/v1/documents/{public_id}", json={
        "expected_revision": 1,
        "title": "Mid-Term Physics Exam",
        "instructions": "Attempt all sections neatly.",
        "mcqs": edited_mcqs,
        "shorts": [
            {"text": "Teacher-edited short question on momentum.", "marks": 3},
            {"text": created["paper"]["shorts"][1], "marks": 2},
        ],
        "longs": [{"text": created["paper"]["longs"][0], "marks": 8}],
    }, headers={"X-CSRF-Token": csrf})
    assert patched.status_code == 200
    body = patched.get_json()
    assert body["document"]["revision"] == 2
    snap = body["paper"]

    # Edited questions are marked modified & not verified; unedited keep modified=False.
    assert snap["mcqs"][0]["modified"] is True
    assert snap["mcqs"][0]["verified"] is False
    assert snap["mcqs"][1]["modified"] is False
    assert snap["short_items"][0]["modified"] is True
    assert snap["short_items"][1]["modified"] is False

    # Synchronized totals: (2 + 1) + (3 + 2) + (8) = 16 marks.
    assert snap["mcqTotalMarks"] == 3
    assert snap["shortTotalMarks"] == 5
    assert snap["longTotalMarks"] == 8
    assert snap["marks"] == 16
    assert "Teacher-edited MCQ: SI unit of force?  ->  (A) Newton" in body["answer_key"]
    assert "Attempt all sections neatly." in body["paper_text"]

    # Student PDF reflects edited wording & marks and NEVER exposes answer key.
    pdf_resp = raw.get(f"/paper/{public_id}/paper.pdf")
    assert pdf_resp.status_code == 200
    pdf_doc = pymupdf.open(stream=pdf_resp.data, filetype="pdf")
    pdf_text = "\n".join(page.get_text() for page in pdf_doc)
    assert "Teacher-edited MCQ: SI unit of force?" in pdf_text
    assert "Total marks: 16" in pdf_text
    assert "ANSWER KEY" not in pdf_text

    # Reorder MCQs via API -> answer key stays synchronized with new order.
    reordered = raw.patch(f"/api/v1/documents/{public_id}", json={
        "expected_revision": 2,
        "mcq_order": [1, 0],
    }, headers={"X-CSRF-Token": csrf})
    assert reordered.status_code == 200
    assert reordered.get_json()["paper"]["mcqs"][1]["text"] == "Teacher-edited MCQ: SI unit of force?"
    assert "2. Teacher-edited MCQ: SI unit of force?  ->  (A) Newton" in reordered.get_json()["answer_key"]

    # Editing, reordering, and downloading consumed 0 additional credits.
    assert raw.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 1


def test_optimistic_concurrency_conflict_and_finalize_locks_paper(app):
    raw = FlaskClient(app)
    csrf = register(raw, "lock@example.test")
    created = raw.post("/api/v1/papers", json={
        "level": "9", "subject": "Chemistry", "mcq_count": 2, "short_count": 1, "long_count": 1,
    }, headers={"X-CSRF-Token": csrf}).get_json()
    public_id = created["public_id"]

    # Revision 1 -> 2 succeeds.
    ok = raw.patch(f"/api/v1/documents/{public_id}", json={
        "expected_revision": 1, "title": "Updated Title A",
    }, headers={"X-CSRF-Token": csrf})
    assert ok.status_code == 200

    # Stale revision 1 edit is rejected with 409 Conflict (never silently overwrites).
    conflict = raw.patch(f"/api/v1/documents/{public_id}", json={
        "expected_revision": 1, "title": "Stale Overwrite B",
    }, headers={"X-CSRF-Token": csrf})
    assert conflict.status_code == 409

    # Finalize with stale revision -> 409; with revision 2 -> 200.
    assert raw.post(f"/api/v1/documents/{public_id}/finalize", json={"expected_revision": 1},
                    headers={"X-CSRF-Token": csrf}).status_code == 409
    fin = raw.post(f"/api/v1/documents/{public_id}/finalize", json={"expected_revision": 2},
                   headers={"X-CSRF-Token": csrf})
    assert fin.status_code == 200
    assert fin.get_json()["document"]["status"] == "finalized"

    # Mutating or replacing on a finalized paper is blocked (400).
    assert raw.patch(f"/api/v1/documents/{public_id}", json={
        "expected_revision": 2, "title": "After Finalize",
    }, headers={"X-CSRF-Token": csrf}).status_code == 400
    assert raw.post(f"/api/v1/documents/{public_id}/replace", json={
        "expected_revision": 2, "kind": "mcq", "index": 0,
    }, headers={"X-CSRF-Token": csrf}).status_code == 400

    # Reading, revision history, and PDF download still work at 0 credits.
    assert raw.get(f"/api/v1/documents/{public_id}/revisions").status_code == 200
    assert raw.get(f"/paper/{public_id}/paper.pdf").status_code == 200
    assert raw.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 1


def test_single_question_replacement_zero_credits_and_abuse_rate_limit(app):
    raw = FlaskClient(app)
    csrf = register(raw, "replace@example.test")
    created = raw.post("/api/v1/papers", json={
        "level": "10", "subject": "Physics", "mcq_count": 3, "short_count": 2, "long_count": 1,
    }, headers={"X-CSRF-Token": csrf}).get_json()
    public_id = created["public_id"]
    rev = 1
    first_mcq = created["paper"]["mcqs"][0]["text"]

    # Replace MCQ #0 -> changes question, keeps marks, uses 0 credits.
    r1 = raw.post(f"/api/v1/documents/{public_id}/replace", json={
        "expected_revision": rev, "kind": "mcq", "index": 0,
    }, headers={"X-CSRF-Token": csrf})
    assert r1.status_code == 200
    assert r1.get_json()["paper"]["mcqs"][0]["text"] != first_mcq
    rev = r1.get_json()["document"]["revision"]
    assert raw.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 1

    # Hit the per-draft replacement cap -> next replacement rejected with 429.
    for _ in range(MAX_DRAFT_REPLACEMENTS - 1):
        res = raw.post(f"/api/v1/documents/{public_id}/replace", json={
            "expected_revision": rev, "kind": "short", "index": 0,
        }, headers={"X-CSRF-Token": csrf})
        assert res.status_code == 200
        rev = res.get_json()["document"]["revision"]

    blocked = raw.post(f"/api/v1/documents/{public_id}/replace", json={
        "expected_revision": rev, "kind": "short", "index": 0,
    }, headers={"X-CSRF-Token": csrf})
    assert blocked.status_code == 429
    # Still only 1 generation credit consumed.
    assert raw.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 1


def test_cross_user_isolation_and_html_editor_flow(app):
    owner = FlaskClient(app)
    c_owner = register(owner, "doc-owner@example.test")
    stranger = FlaskClient(app)
    c_stranger = register(stranger, "doc-stranger@example.test")

    gen = owner.post("/generate", data={
        "csrf_token": c_owner, "level": "9", "subject": "Physics",
        "mcq_count": "2", "short_count": "1", "long_count": "1",
    })
    public_id = gen.location.rsplit("/", 1)[-1]

    # Stranger cannot view, edit, replace, finalize, or delete owner's document.
    assert stranger.get(f"/paper/{public_id}").status_code == 404
    assert stranger.get(f"/paper/{public_id}/edit").status_code == 404
    assert stranger.get(f"/api/v1/documents/{public_id}").status_code == 404
    assert stranger.patch(f"/api/v1/documents/{public_id}", json={"expected_revision": 1, "title": "Hack"},
                          headers={"X-CSRF-Token": c_stranger}).status_code == 404
    assert stranger.delete(f"/api/v1/documents/{public_id}", headers={"X-CSRF-Token": c_stranger}).status_code == 404

    # Owner can open HTML editor and reorder/finalize cleanly.
    edit_page = owner.get(f"/paper/{public_id}/edit")
    assert edit_page.status_code == 200
    assert "DRAFT EDITOR · REVISION 1" in edit_page.text
    reorder_resp = owner.post(f"/paper/{public_id}/reorder", data={
        "csrf_token": c_owner, "expected_revision": "1",
        "kind": "mcq", "index": "0", "direction": "down",
    })
    assert reorder_resp.status_code == 302
    fin_resp = owner.post(f"/paper/{public_id}/finalize", data={
        "csrf_token": c_owner, "expected_revision": "2",
    })
    assert fin_resp.status_code == 302
    assert "FINALIZED PAPER" in owner.get(f"/paper/{public_id}").text

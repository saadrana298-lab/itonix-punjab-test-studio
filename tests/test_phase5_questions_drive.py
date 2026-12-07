"""Phase 5 tests: structured reviewed question bank, strict chapter/medium/edition filtering, and Drive sync."""

import json
from flask.testing import FlaskClient

from punjab_test_studio.web.database import db
from punjab_test_studio.web.drive_sync import (
    DRIVE_FOLDER_MIME,
    DriveTransientError,
    download_authorized_library_book,
    list_library_books,
    review_library_book,
    run_sync_step,
    start_sync_run,
)
from test_security import register


class FakeDriveClient:
    """Mock Google Drive API v3 supporting recursive folders, pagination, transient errors, and downloads."""

    def __init__(self, pages: dict, file_bytes: dict | None = None, fail_once_keys: set | None = None):
        self.pages = pages  # (folder_id, page_token) -> response dict
        self.file_bytes = file_bytes or {}
        self.fail_once = set(fail_once_keys or ())
        self.calls = []

    def list_children(self, folder_id: str, page_token: str | None = None, page_size: int = 100) -> dict:
        key = (folder_id, page_token)
        self.calls.append(key)
        if key in self.fail_once:
            self.fail_once.remove(key)
            raise DriveTransientError("Simulated transient 503 error")
        return self.pages.get(key, {"files": []})

    def download_file_bytes(self, file_id: str, max_bytes: int = 10 * 1024 * 1024) -> bytes:
        return self.file_bytes[file_id]


def test_reviewed_question_workflow_strict_filtering_and_shortage_reporting(client, app):
    teacher = FlaskClient(app)
    c_t = register(teacher, "teacher-q@example.test")

    # Ordinary teacher cannot add or review platform questions.
    assert teacher.post("/api/v1/admin/reviewed-questions", json={
        "level": "9", "subject": "Physics", "chapter": "Kinematics", "kind": "short", "prompt_text": "Define speed."
    }, headers={"X-CSRF-Token": c_t}).status_code == 403

    # Reviewer adds questions in Chapter 1 ("Physical Quantities and Measurements") and Chapter 2 ("Kinematics").
    # They start as DRAFT even with source page citations — never auto-verified!
    q1 = client.post("/api/v1/admin/reviewed-questions", json={
        "level": "9", "subject": "Physics", "chapter": "Kinematics",
        "medium": "English Medium", "textbook_edition": "New SNC 2023",
        "source_page_ref": "p. 34", "kind": "mcq",
        "prompt_text": "SI unit of velocity is:",
        "options": ["m/s", "m/s^2", "N", "J"], "correct_answer": "m/s",
    }).get_json()["question"]
    assert q1["review_status"] == "draft"

    q2 = client.post("/api/v1/admin/reviewed-questions", json={
        "level": "9", "subject": "Physics", "chapter": "Kinematics",
        "medium": "English Medium", "textbook_edition": "New SNC 2023",
        "source_page_ref": "p. 36", "kind": "short",
        "prompt_text": "Differentiate between distance and displacement.",
    }).get_json()["question"]

    q_other_ch = client.post("/api/v1/admin/reviewed-questions", json={
        "level": "9", "subject": "Physics", "chapter": "Physical Quantities and Measurements",
        "medium": "English Medium", "textbook_edition": "New SNC 2023",
        "kind": "short", "prompt_text": "Define base quantities.",
    }).get_json()["question"]

    q_other_ed = client.post("/api/v1/admin/reviewed-questions", json={
        "level": "9", "subject": "Physics", "chapter": "Kinematics",
        "medium": "English Medium", "textbook_edition": "Old 2018",
        "kind": "short", "prompt_text": "Old edition kinematics question.",
    }).get_json()["question"]

    # Before review, reviewed_only reports exact shortage (422) and releases credit (0 credits charged!).
    short_before = teacher.post("/api/v1/papers", json={
        "level": "9", "subject": "Physics", "chapters": ["Kinematics"],
        "mcq_count": 1, "short_count": 1, "long_count": 0,
        "generation_mode": "reviewed_only", "edition": "New SNC 2023",
    }, headers={"X-CSRF-Token": c_t})
    assert short_before.status_code == 422
    assert short_before.get_json()["shortages"]["mcq"]["available"] == 0
    assert teacher.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 0

    # Approve all 4 questions as reviewed.
    for q in (q1, q2, q_other_ch, q_other_ed):
        res = client.post(f"/api/v1/admin/reviewed-questions/{q['id']}/review", json={
            "decision": "reviewed", "note": "Verified against PCTB book"
        })
        assert res.status_code == 200
        assert res.get_json()["question"]["review_status"] == "reviewed"

    # Strict chapter + edition filter succeeds for 1 MCQ + 1 short in Kinematics (New SNC 2023).
    ok = teacher.post("/api/v1/papers", json={
        "level": "9", "subject": "Physics", "chapters": ["Kinematics"],
        "mcq_count": 1, "short_count": 1, "long_count": 0,
        "generation_mode": "reviewed_only", "edition": "New SNC 2023",
    }, headers={"X-CSRF-Token": c_t})
    assert ok.status_code == 200
    paper = ok.get_json()["paper"]
    assert paper["mcqs"][0]["text"] == "SI unit of velocity is:"
    assert paper["mcqs"][0]["verified"] is True
    assert paper["shorts"] == ["Differentiate between distance and displacement."]

    # Requesting 2 shorts from Kinematics + New SNC 2023 MUST fail with shortage (cannot pull from other chapter or Old 2018 edition!).
    short_strict = teacher.post("/api/v1/papers", json={
        "level": "9", "subject": "Physics", "chapters": ["Kinematics"],
        "mcq_count": 0, "short_count": 2, "long_count": 0,
        "generation_mode": "reviewed_only", "edition": "New SNC 2023",
    }, headers={"X-CSRF-Token": c_t})
    assert short_strict.status_code == 422
    assert short_strict.get_json()["shortages"]["short"]["available"] == 1


def test_drive_sync_pagination_retry_resume_changed_missing_and_private_access(client, app):
    teacher = FlaskClient(app)
    register(teacher, "reader@example.test")

    root_id = "19dv241mY6lhMMCa6ARYEPdFe7C-SvgCv"
    cat_json = json.dumps([
        {"filename": "physics-9.pdf", "title": "PCTB Physics 9 (SNC)", "level": "9", "subject": "Physics", "edition": "New SNC 2023"}
    ]).encode("utf-8")

    # Pass 1: 2 pages in root + 1 nested subfolder + 1 catalogue JSON + transient error on page 2.
    pages_pass1 = {
        (root_id, None): {
            "nextPageToken": "p2",
            "files": [
                {"id": "cat-file-1", "name": "catalogue.json", "mimeType": "application/json", "size": "120"},
                {"id": "folder-sub1", "name": "Class 9", "mimeType": DRIVE_FOLDER_MIME},
            ],
        },
        (root_id, "p2"): {
            "files": [
                {"id": "pdf-root-1", "name": "chemistry-10.pdf", "mimeType": "application/pdf",
                 "size": "1024", "md5Checksum": "aaa111", "modifiedTime": "2026-10-01T10:00:00Z"},
            ],
        },
        ("folder-sub1", None): {
            "files": [
                {"id": "pdf-sub-1", "name": "physics-9.pdf", "mimeType": "application/pdf",
                 "size": "2048", "md5Checksum": "bbb222", "modifiedTime": "2026-10-02T10:00:00Z"},
            ],
        },
    }
    drive1 = FakeDriveClient(
        pages_pass1,
        file_bytes={"cat-file-1": cat_json, "pdf-sub-1": b"%PDF-1.7 physics book"},
        fail_once_keys={(root_id, "p2")},
    )

    with app.app_context():
        admin_user = db().execute("SELECT * FROM users WHERE email='teacher@example.test'").fetchone()
        teacher_user = db().execute("SELECT * FROM users WHERE email='reader@example.test'").fetchone()

        # Step 1 (max_pages=1) pauses cleanly with cursor saved.
        run1 = start_sync_run(actor=admin_user, root_folder_id=root_id)
        step1 = run_sync_step(run1["id"], actor=admin_user, max_pages=1, client=drive1)
        assert step1["status"] == "paused"

        # Step 2 resumes from saved cursor, retries transient 503 on page 2, and finishes subfolder!
        step2 = run_sync_step(run1["id"], actor=admin_user, max_pages=5, client=drive1)
        assert step2["status"] == "completed"
        assert step2["files_discovered"] == 2
        assert step2["files_added"] == 2
        assert step2["files_marked_missing"] == 0

        books = list_library_books(include_unpublished=True)
        by_did = {b["drive_file_id"]: b for b in books}
        assert by_did["pdf-sub-1"]["title"] == "PCTB Physics 9 (SNC)"
        assert by_did["pdf-sub-1"]["publication_status"] == "draft"

        # Private authorization: unpublished Drive book CANNOT be downloaded by ordinary teacher.
        try:
            download_authorized_library_book(by_did["pdf-sub-1"]["id"], user=teacher_user, client=drive1)
            assert False, "Expected PermissionError for unpublished book"
        except PermissionError:
            pass

        # Admin reviews & publishes physics-9 -> now teacher CAN download via server proxy.
        review_library_book(by_did["pdf-sub-1"]["id"], actor=admin_user, updates={"publication_status": "published"})
        raw_pdf, fname = download_authorized_library_book(by_did["pdf-sub-1"]["id"], user=teacher_user, client=drive1)
        assert raw_pdf == b"%PDF-1.7 physics book"
        assert fname.endswith(".pdf")

        # Pass 2: chemistry-10 is removed from Drive, physics-9 has updated checksum & renamed path!
        pages_pass2 = {
            (root_id, None): {
                "files": [
                    {"id": "pdf-sub-1", "name": "physics-9-v2.pdf", "mimeType": "application/pdf",
                     "size": "4096", "md5Checksum": "ccc333", "modifiedTime": "2026-11-01T10:00:00Z"},
                ],
            },
        }
        drive2 = FakeDriveClient(pages_pass2)
        run2 = start_sync_run(actor=admin_user, root_folder_id=root_id)
        done2 = run_sync_step(run2["id"], actor=admin_user, max_pages=5, client=drive2)
        assert done2["status"] == "completed"
        assert done2["files_updated"] == 1
        assert done2["files_marked_missing"] == 1

        after = {b["drive_file_id"]: b for b in list_library_books(include_unpublished=True)}
        # Missing book is flagged 'missing' (NOT deleted), preserving provenance!
        assert after["pdf-root-1"]["sync_status"] == "missing"
        # Renamed/changed file matched by stable drive_file_id (no duplicate row created).
        assert len(after) == 2
        assert after["pdf-sub-1"]["drive_md5"] == "ccc333"
        assert after["pdf-sub-1"]["drive_path"] == "physics-9-v2.pdf"

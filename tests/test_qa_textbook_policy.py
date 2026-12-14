"""Phase 4 QA: Current-textbook edition policy on generation, replacement, and saved-paper access."""

import pytest

from punjab_test_studio.web.database import db
from punjab_test_studio.web.drive_sync import review_library_book
from punjab_test_studio.web.papers import replace_draft_question
from punjab_test_studio.web.time_utils import utc_now


def _seed_edition_book(client, app, *, edition: str, prompts: list[str], source_url: str = "https://pectaa.edu.pk/curriculum-compliance/"):
    with app.app_context():
        now = db().ts(utc_now())
        row = db().execute(
            "INSERT INTO library_books(title, level, subject, medium, edition, created_at, updated_at) "
            "VALUES (?, '10', 'Physics', 'English Medium', ?, ?, ?) RETURNING id",
            (f"Physics 10 {edition}", edition, now, now),
        ).fetchone()
        book_id = row["id"]
        actor = db().execute("SELECT * FROM users WHERE email='teacher@example.test'").fetchone()
        review_library_book(
            book_id,
            actor=actor,
            updates={
                "publication_status": "published",
                "approve_current_edition": True,
                "edition_source_url": source_url,
            },
        )
    for idx, text in enumerate(prompts):
        r = client.post(
            "/api/v1/admin/reviewed-questions",
            json={
                "level": "10",
                "subject": "Physics",
                "chapter": "Thermal Physics",
                "medium": "English Medium",
                "textbook_edition": edition,
                "source_book_id": book_id,
                "source_page_ref": f"p. {10 + idx}",
                "kind": "short",
                "prompt_text": text,
            },
        )
        assert r.status_code == 201, r.get_data(as_text=True)
        qid = r.get_json()["question"]["id"]
        assert client.post(f"/api/v1/admin/reviewed-questions/{qid}/review", json={"decision": "reviewed"}).status_code == 200
    return book_id


def test_replacement_enforces_current_edition_and_never_falls_back_to_old_book(client, app):
    app.config["CURRENT_TEXTBOOKS_ONLY"] = True
    _seed_edition_book(client, app, edition="2020", prompts=["Old 2020 Q1?", "Old 2020 Q2?"])
    cur_id = _seed_edition_book(client, app, edition="2026-27", prompts=["Current 2026 Q1?", "Current 2026 Q2?"])

    gen = client.post(
        "/api/v1/papers",
        json={
            "level": "10",
            "subject": "Physics",
            "chapters": ["Thermal Physics"],
            "mcq_count": 0,
            "short_count": 1,
            "long_count": 0,
        },
    )
    assert gen.status_code == 200, gen.get_data(as_text=True)
    pub_id = gen.get_json()["public_id"]
    first_item = gen.get_json()["paper"]["short_items"][0]
    assert first_item["source_book_id"] == cur_id
    assert first_item["textbook_edition"] == "2026-27"
    assert first_item["source_page_ref"].startswith("p. ")

    # Save paper before simulating current-book content change.
    assert client.post(f"/paper/{pub_id}/save").status_code == 302

    # Valid replacement draws ONLY the other current 2026-27 question with intact citation!
    with app.app_context():
        user = db().execute("SELECT * FROM users WHERE email='teacher@example.test'").fetchone()
        rep = replace_draft_question(pub_id, user=user, expected_revision=1, kind="short", index=0)
    rep_item = rep["paper"]["short_items"][0]
    assert rep_item["text"] != first_item["text"]
    assert rep_item["source_book_id"] == cur_id
    assert rep_item["textbook_edition"] == "2026-27"
    assert rep_item["source_page_ref"].startswith("p. ")

    # Now mark the 2026-27 book as missing -> replacement MUST fail (never fall back to 2020!)
    # while the existing saved paper remains readable & downloadable!
    with app.app_context():
        with db().transaction():
            db().execute("UPDATE library_books SET sync_status='missing' WHERE id=?", (cur_id,))
        user = db().execute("SELECT * FROM users WHERE email='teacher@example.test'").fetchone()
        with pytest.raises(ValueError, match="No alternate reviewed question"):
            replace_draft_question(pub_id, user=user, expected_revision=2, kind="short", index=0)

    # Existing paper document, PDF, and saved-library copy remain fully accessible!
    assert client.get(f"/paper/{pub_id}").status_code == 200
    assert client.get(f"/paper/{pub_id}/paper.pdf").status_code == 200
    assert len(client.get("/api/v1/saved").get_json()["saved"]) == 1


def test_edition_approval_requires_official_https_pectaa_or_pctb_url(app, client):
    with app.app_context():
        now = db().ts(utc_now())
        book_id = db().execute(
            "INSERT INTO library_books(title, level, subject, medium, edition, created_at, updated_at) "
            "VALUES ('Test Book', '10', 'Physics', 'English Medium', '2026-27', ?, ?) RETURNING id",
            (now, now),
        ).fetchone()["id"]
        actor = db().execute("SELECT * FROM users WHERE email='teacher@example.test'").fetchone()
        # Reject untrusted source URL or plain http!
        for bad_url in ("", "http://pectaa.edu.pk/curriculum-compliance/", "https://random-blog.example/book"):
            with pytest.raises(ValueError, match="official PECTAA/PCTB HTTPS"):
                review_library_book(
                    book_id,
                    actor=actor,
                    updates={
                        "publication_status": "published",
                        "approve_current_edition": True,
                        "edition_source_url": bad_url,
                    },
                )


def test_v2_ncp_2023_syllabus_and_catalog_alignment():
    from punjab_test_studio.core.books import load_catalog
    from punjab_test_studio.core.catalog import chapters_of

    assert chapters_of("10", "Physics")[0] == "Thermal Physics"
    assert chapters_of("10", "Physics")[-1] == "Space and Environment"
    assert chapters_of("10", "Mathematics")[0] == "Complex Numbers"
    assert chapters_of("10", "Computer Science")[0] == "Operating Systems: Structure and Services"
    assert chapters_of("11", "Computer Science") == chapters_of("ics1", "Computer Science")
    assert "Python Programming" in chapters_of("11", "Computer Science")
    assert chapters_of("12", "Computer Science") == chapters_of("ics2", "Computer Science")
    assert chapters_of("12", "Computer Science")[0] == "Computer Networks"
    assert chapters_of("12", "Mathematics")[0] == "Graphical Representation of Functions"
    assert chapters_of("12", "Pakistan Studies") == chapters_of("ics2", "Pakistan Studies")
    assert chapters_of("12", "Pakistan Studies")[0] == "Islam and Pakistan"

    cat = load_catalog()
    pctb = [b for b in cat if b.get("group") == "pctb"]
    assert len(pctb) >= 50
    assert all(b.get("status") != "rejected-old-edition" for b in cat)
    assert {b["level"] for b in pctb} == {"9", "10", "11", "12"}


def test_drive_catalogue_csv_disambiguates_same_filename_across_class_folders(app, client):
    from punjab_test_studio.web.drive_sync import (
        DRIVE_FOLDER_MIME,
        list_library_books,
        run_sync_step,
        start_sync_run,
    )
    from test_phase5_questions_drive import FakeDriveClient

    root_id = "19dv241mY6lhMMCa6ARYEPdFe7C-SvgCv"
    csv_bytes = (
        "relative_path,filename,title,level,subject,medium,edition,year,source_url\n"
        "Class 11/physics.pdf,physics.pdf,Class 11 Physics — PECTAA NCP-2023 (2025-26),11,Physics,English Medium,PECTAA NCP-2023 (2025-26),2025,https://pectaa.edu.pk/curriculum-compliance/\n"
        "Class 12/physics.pdf,physics.pdf,Class 12 Physics — PECTAA NCP-2023 (2026-27),12,Physics,English Medium,PECTAA NCP-2023 (2026-27),2026,https://pectaa.edu.pk/curriculum-compliance/\n"
    ).encode("utf-8")
    pages = {
        (root_id, None): {
            "files": [
                {"id": "cat-csv", "name": "Catalogue.csv", "mimeType": "text/csv", "size": str(len(csv_bytes))},
                {"id": "dir-11", "name": "Class 11", "mimeType": DRIVE_FOLDER_MIME},
                {"id": "dir-12", "name": "Class 12", "mimeType": DRIVE_FOLDER_MIME},
            ]
        },
        ("dir-11", None): {
            "files": [{"id": "phy-11", "name": "physics.pdf", "mimeType": "application/pdf", "size": "47429142", "md5Checksum": "m11"}]
        },
        ("dir-12", None): {
            "files": [{"id": "phy-12", "name": "physics.pdf", "mimeType": "application/pdf", "size": "77013381", "md5Checksum": "m12"}]
        },
    }
    fake_drive = FakeDriveClient(pages, file_bytes={"cat-csv": csv_bytes})
    with app.app_context():
        actor = db().execute("SELECT * FROM users WHERE email='teacher@example.test'").fetchone()
        run = start_sync_run(actor=actor, root_folder_id=root_id)
        done = run_sync_step(run["id"], actor=actor, max_pages=10, client=fake_drive)
        assert done["status"] == "completed"
        by_id = {b["drive_file_id"]: b for b in list_library_books(include_unpublished=True)}
        assert by_id["phy-11"]["level"] == "11"
        assert by_id["phy-11"]["edition"] == "PECTAA NCP-2023 (2025-26)"
        assert by_id["phy-11"]["current_edition_approved"] is False
        assert by_id["phy-12"]["level"] == "12"
        assert by_id["phy-12"]["edition"] == "PECTAA NCP-2023 (2026-27)"
        assert by_id["phy-12"]["current_edition_approved"] is False


def test_teacher_textbook_library_page_and_builder_preselection(client, app):
    with app.app_context():
        now = db().ts(utc_now())
        pub_id = db().execute(
            "INSERT INTO library_books(source_type, drive_file_id, title, level, subject, medium, edition, "
            "publication_status, sync_status, created_at, updated_at) "
            "VALUES ('google_drive', 'drv-c12-cs', 'Class 12 Computer Science V2', '12', 'Computer Science', "
            "'English Medium', 'PECTAA NCP-2023 (2026-27)', 'published', 'active', ?, ?) RETURNING id",
            (now, now),
        ).fetchone()["id"]
        db().execute(
            "INSERT INTO library_books(source_type, drive_file_id, title, level, subject, medium, edition, "
            "publication_status, sync_status, created_at, updated_at) "
            "VALUES ('google_drive', 'drv-draft', 'Unpublished Draft Book', '12', 'Physics', "
            "'English Medium', '2026-27', 'draft', 'pending_review', ?, ?)",
            (now, now),
        )

    res = client.get("/library?level=12&q=Computer")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "Class 12 Computer Science V2" in html
    assert f"/library/books/{pub_id}/download" in html
    assert "Unpublished Draft Book" not in html

    builder = client.get("/?level=12&subject=Computer+Science&medium=English+Medium")
    assert builder.status_code == 200
    b_html = builder.get_data(as_text=True)
    assert "Computer Networks" in b_html
    assert "Cybersecurity and Safe Digital Collaboration" in b_html

"""Admin Panel tests: books folder, manual books, manual questions."""

import io

from punjab_test_studio.core import (add_question, books_summary,
                                     custom_bank_for, generate_paper,
                                     list_books)


def test_admin_dashboard_and_books_pages(client):
    html = client.get("/admin/").get_data(as_text=True)
    assert "Admin Panel" in html
    assert "Books in catalog" in html
    html = client.get("/admin/books").get_data(as_text=True)
    assert "Reference books" in html
    assert "Add a book manually" in html


def test_admin_api_summary_and_catalog(client):
    data = client.get("/api/v1/admin/summary").get_json()
    assert data["catalog_books"] > 60
    assert data["files_present"] == 0  # isolated temp books folder
    books = client.get("/api/v1/admin/books").get_json()["books"]
    assert len(books) == data["total_books"]
    assert all(not b["present"] for b in books)


def test_manual_book_add_upload_and_delete(client, app):
    resp = client.post("/api/v1/admin/books", json={
        "title": "My Physics Book", "level": "9", "subject": "Physics",
        "edition": "New SNC 2023", "chapters": ["Units", "Motion"]})
    assert resp.status_code == 201
    book_id = resp.get_json()["book"]["id"]
    resp = client.post("/api/v1/admin/books/upload", data={
        "title": "Uploaded Book", "level": "10", "subject": "Biology",
        "pdf": (io.BytesIO(b"%PDF-1.4 fake"), "uploaded-book.pdf")},
        content_type="multipart/form-data")
    assert resp.status_code == 201
    uploaded = resp.get_json()["book"]
    assert uploaded["file"].startswith("manual/")
    books = client.get("/api/v1/admin/books").get_json()["books"]
    mine = [b for b in books if b["source"] != "catalog"]
    assert len(mine) == 2
    assert [b for b in mine if b["id"] == uploaded["id"]][0]["present"]
    assert client.delete(
        "/api/v1/admin/books/%s" % book_id).status_code == 200
    assert client.delete(
        "/api/v1/admin/books/%s" % book_id).status_code == 404


def test_manual_questions_flow_into_paper(client, app, monkeypatch):
    monkeypatch.setenv("PTS_BOOKS_DIR",
                       app.config["BOOKS_PATH"])
    resp = client.post("/admin/questions/add", data={
        "level": "9", "subject": "Physics", "kind": "mcq",
        "question": "Manual MCQ: unit of force?",
        "option1": "Newton", "option2": "Joule",
        "option3": "Watt", "option4": "Pascal", "answer": "Newton"})
    assert resp.status_code == 302
    resp = client.post("/admin/questions/bulk", data={
        "level": "9", "subject": "Physics", "kind": "short",
        "text": "Manual short one?\nManual short two?\n"})
    assert resp.status_code == 302
    bank = custom_bank_for("9", "Physics")
    assert bank["mcq"][0][0].startswith("Manual MCQ")
    assert bank["short"] == ["Manual short one?", "Manual short two?"]
    from punjab_test_studio.core.generators import get_questions
    merged = get_questions("Physics", "Physical Quantities and "
                           "Measurements", "9")
    assert merged["mcq"][0][0] == "Manual MCQ: unit of force?"
    assert merged["short"][:2] == ["Manual short one?",
                                   "Manual short two?"]
    seen_mcq, seen_short = set(), set()
    for _ in range(5):
        paper = generate_paper(level="9", subject="Physics",
                               mcq_count=25, short_count=25,
                               long_count=8)
        seen_mcq.update(q["text"] for q in paper["mcqs"])
        seen_short.update(paper["shorts"])
    assert "Manual MCQ: unit of force?" in seen_mcq
    assert "Manual short one?" in seen_short
    summary = books_summary(app.config["BOOKS_PATH"])
    assert summary["custom_questions"]["mcq"] == 1
    assert summary["custom_questions"]["short"] == 2


def test_import_books_from_folder(client, app, tmp_path):
    src = tmp_path / "downloads"
    (src / "pctb" / "class-9").mkdir(parents=True)
    (src / "pctb" / "class-9" / "physics-em.pdf").write_bytes(b"%PDF x")
    resp = client.post("/api/v1/admin/books/import",
                       json={"folder": str(src)})
    assert resp.get_json() == {"copied": 1, "skipped": 0}
    resp = client.post("/api/v1/admin/books/import",
                       json={"folder": str(src)})
    assert resp.get_json() == {"copied": 0, "skipped": 1}
    books = list_books(app.config["BOOKS_PATH"])
    present = [b for b in books if b["present"]]
    assert any(b["file"].endswith("physics-em.pdf") for b in present)
    assert (tmp_path / "books" / "pctb" / "class-9" /
            "physics-em.pdf").exists()

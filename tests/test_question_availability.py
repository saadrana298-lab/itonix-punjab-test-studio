"""Availability and review controls exercise the normal authenticated routes."""
from flask.testing import FlaskClient

from punjab_test_studio.web.database import db
from punjab_test_studio.web.time_utils import utc_now
from test_security import register


PATH = "/api/v1/question-availability?level=9&subject=Mathematics"
BATCH = "/admin/reviewed-questions/approve-selected"


def drafts(client, app):
    app.config["CURRENT_TEXTBOOKS_ONLY"] = True
    with app.app_context():
        ts = db().ts(utc_now())
        book = db().execute(
            "INSERT INTO library_books(title,level,subject,medium,edition,created_at,updated_at) "
            "VALUES('Mathematics','9','Mathematics','English Medium','2025',?,?) RETURNING id",
            (ts, ts),
        ).fetchone()["id"]
    ids = []
    for chapter in ("Real Numbers", "Logarithms", "Probability"):
        for kind in ("short", "mcq", "long"):
            r = client.post("/api/v1/admin/reviewed-questions", json=dict(
                level="9", subject="Mathematics", chapter=chapter, medium="English Medium",
                textbook_edition="2025", source_book_id=book, source_page_ref="Unit outcomes",
                kind=kind, prompt_text="Check " + chapter + kind, options=["A", "B", "C", "D"],
                correct_answer="C"))
            assert r.status_code == 201
            ids.append(r.json["question"]["id"])
    return book, ids


def test_review_lifecycle_and_counts(client, app):
    book, ids = drafts(client, app)
    assert FlaskClient(app).get(PATH).status_code == 401
    assert client.get(PATH + "&medium=bad").status_code == 400
    assert client.get(PATH).json["chapters"]["Real Numbers"]["mcq"] == 0
    page = client.get("/admin/reviewed-questions?chapter=Real+Numbers").text
    assert "Proposed answer" in page and "Check Logarithms" not in page
    r = client.post(BATCH, data=dict(question_id=ids, confirm_review="1"))
    assert r.status_code == 302 and "error=" not in r.location
    assert client.get(PATH).json["chapters"]["Real Numbers"]["mcq"] == 0
    r = client.post(f"/admin/drive/books/{book}/review", data=dict(
        approve_current_edition="1", publication_status="published",
        edition_source_url="https://pectaa.edu.pk/curriculum-compliance/"))
    assert "error=" not in r.location
    r = client.get(PATH)
    assert r.json["chapters"]["Real Numbers"] == {"short": 1, "long": 1, "mcq": 1}
    assert "no-store" in r.cache_control.to_header()
    assert "Check Real" not in r.text and "answer" not in r.text
    for flt in ("&medium=Urdu+Medium", "&edition=2019"):
        assert client.get(PATH + flt).json["chapters"]["Real Numbers"]["mcq"] == 0
    assert client.get("/api/v1/me").json["entitlement"]["free_used"] == 0
    with app.app_context():
        assert db().execute("SELECT count(*) AS n FROM audit_events WHERE action='question.batch_reviewed' "
                            "AND actor_user_id IS NOT NULL").fetchone()["n"] == 1
    for _ in range(3):
        r = client.post("/api/v1/papers", json=dict(
            level="9", subject="Mathematics", mcq_count=1, short_count=1, long_count=1))
        assert r.status_code == 200
        paper = r.json["versions"][0]["paper"]
        assert {paper[k][0]["chapter"] for k in ("mcqs", "short_items", "long_items")} == {
            "Real Numbers", "Logarithms", "Probability"}


def test_single_chapter_is_strict_for_form_api_and_versions(client, app):
    book, ids = drafts(client, app)
    client.post(BATCH, data=dict(question_id=ids, confirm_review="1"))
    client.post(f"/admin/drive/books/{book}/review", data=dict(
        approve_current_edition="1", publication_status="published",
        edition_source_url="https://pectaa.edu.pk/curriculum-compliance/"))
    cfg = dict(level="9", subject="Mathematics", mcq_count=1, short_count=1, long_count=1)
    assert client.post("/generate", data=dict(cfg, explicit_chapters="1")).status_code == 400
    assert client.post("/api/v1/papers", json=dict(cfg, chapters=[])).status_code == 400
    for chapter in ("Real Numbers", "Logarithms", "Probability"):
        one = dict(cfg, chapters=[chapter])
        assert client.post("/generate", data=dict(one, explicit_chapters="1", mcq_count=2)).status_code == 422
        result = client.post("/api/v1/papers", json=dict(one, version_count=3)).json
        for version in result["versions"]:
            paper = version["paper"]
            assert paper["chapters"] == [chapter]
            assert all(paper[k][0]["chapter"] == chapter for k in ("mcqs", "short_items", "long_items"))
    assert client.get("/api/v1/me").json["entitlement"]["free_used"] == 9


def test_batch_is_atomic_and_role_bound(client, app):
    _, ids = drafts(client, app)
    raw = FlaskClient(app)
    csrf = register(raw, "ordinary@example.test")
    data = dict(question_id=ids, confirm_review="1")
    assert raw.post(BATCH, data=data).status_code == 400
    assert raw.post(BATCH, data=data, headers={"X-CSRF-Token": csrf}).status_code == 403
    assert client.post(BATCH, data=dict(question_id=ids)).status_code == 400
    for invalid in [ids + [999999], ids + [ids[0]], []]:
        assert "error=" in client.post(BATCH, data=dict(question_id=invalid, confirm_review="1")).location
    with app.app_context():
        assert db().execute("SELECT count(*) AS n FROM questions WHERE review_status='draft'").fetchone()["n"] == len(ids)
    assert client.post(BATCH, data=dict(question_id=ids[:2], confirm_review="1")).status_code == 302
    assert "error=" in client.post(BATCH, data=data).location
    with app.app_context():
        assert db().execute("SELECT count(*) AS n FROM questions WHERE review_status='reviewed'").fetchone()["n"] == 2

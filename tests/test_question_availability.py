"""Availability and review controls exercise the normal authenticated routes."""
from flask.testing import FlaskClient

from punjab_test_studio.web.database import db
from punjab_test_studio.web.time_utils import utc_now
from test_security import register


PATH = "/api/v1/question-availability?level=9&subject=Mathematics"
BATCH = "/admin/reviewed-questions/approve-selected"


def drafts(client, app, *, subject="Mathematics", medium="English Medium", edition="2025",
           chapters=("Real Numbers", "Logarithms", "Probability"), kinds=("short", "mcq", "long"),
           book=None, title=None, tag=""):
    app.config["CURRENT_TEXTBOOKS_ONLY"] = True
    if book is None:
        with app.app_context():
            ts = db().ts(utc_now())
            book = db().execute(
                "INSERT INTO library_books(title,level,subject,medium,edition,created_at,updated_at) "
                "VALUES(?,'9',?,?,?,?,?) RETURNING id",
                (title or subject, subject, medium, edition, ts, ts),
            ).fetchone()["id"]
    ids = []
    for chapter in chapters:
        for kind in kinds:
            r = client.post("/api/v1/admin/reviewed-questions", json=dict(
                level="9", subject=subject, chapter=chapter, medium=medium,
                textbook_edition=edition, source_book_id=book, source_page_ref="Unit outcomes",
                kind=kind, prompt_text="Check " + chapter + kind + tag, options=["A", "B", "C", "D"],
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


def test_class9_urdu_medium_availability_and_chapter_filtering(client, app):
    renamed, other, unselected = "اخلاقِ حسنہ", "حمد", "نعت"
    urdu_book, target_ids = drafts(client, app, subject="Urdu", medium="Urdu Medium", chapters=(renamed,))
    _, other_ids = drafts(client, app, subject="Urdu", medium="Urdu Medium", chapters=(other,), book=urdu_book)
    _, unselected_ids = drafts(client, app, subject="Urdu", medium="Urdu Medium", chapters=(unselected,), book=urdu_book)
    eng_book, eng_ids = drafts(client, app, subject="Urdu", medium="English Medium", chapters=(renamed,), tag=" eng")
    _, unapproved_ids = drafts(
        client, app, subject="Urdu", medium="Urdu Medium", chapters=(renamed,), title="Urdu Unapproved", tag=" unapproved")
    drafts(client, app, subject="Urdu", medium="Urdu Medium", chapters=(renamed,), kinds=("mcq",), book=urdu_book, tag=" draft")

    r = client.post(BATCH, data=dict(
        question_id=target_ids + other_ids + unselected_ids + eng_ids + unapproved_ids, confirm_review="1"))
    assert r.status_code == 302 and "error=" not in r.location
    for book_id in (urdu_book, eng_book):
        r = client.post(f"/admin/drive/books/{book_id}/review", data=dict(
            approve_current_edition="1", publication_status="published",
            edition_source_url="https://pectaa.edu.pk/curriculum-compliance/"))
        assert "error=" not in r.location

    avail = client.get("/api/v1/question-availability", query_string=dict(
        level="9", subject="Urdu", medium="Urdu Medium"))
    assert avail.status_code == 200
    counts = avail.json["chapters"]
    assert counts[renamed] == {"mcq": 1, "short": 1, "long": 1}
    assert counts[other] == {"mcq": 1, "short": 1, "long": 1}
    assert counts[unselected] == {"mcq": 1, "short": 1, "long": 1}
    assert counts["آرام و سکون"] == {"mcq": 0, "short": 0, "long": 0}

    selected = [renamed, other]
    expected = {k: sum(counts[ch][k] for ch in selected) for k in ("mcq", "short", "long")}
    cfg = dict(level="9", subject="Urdu", medium="Urdu Medium", chapters=selected)

    excess = client.post("/api/v1/papers", json=dict(
        cfg, mcq_count=expected["mcq"] + 1, short_count=expected["short"], long_count=expected["long"]))
    assert excess.status_code == 422
    assert excess.json["shortages"]["mcq"]["available"] == expected["mcq"]
    assert excess.json["shortages"]["mcq"]["requested"] == expected["mcq"] + 1
    assert client.get("/api/v1/me").json["entitlement"]["free_used"] == 0

    ok = client.post("/api/v1/papers", json=dict(
        cfg, mcq_count=expected["mcq"], short_count=expected["short"], long_count=expected["long"]))
    assert ok.status_code == 200
    paper = ok.json["paper"]
    assert paper["cls"] == "9" and paper["subject"] == "Urdu"
    assert paper["medium"] == "Urdu Medium" and paper["generation_mode"] == "reviewed_only"
    assert paper["chapters"] == selected
    items = [item for section in ("mcqs", "short_items", "long_items") for item in paper[section]]
    assert len(items) == len(target_ids + other_ids)
    assert {item["source_id"] for item in items} == {f"q:{qid}" for qid in target_ids + other_ids}
    assert all(
        item["chapter"] in selected
        and item["provenance"] == "reviewed_bank"
        and item["source_book_id"] == urdu_book
        and item["textbook_edition"] == "2025"
        and item["source_page_ref"] == "Unit outcomes"
        and item["verified"] is True
        for item in items
    )
    assert client.get("/api/v1/me").json["entitlement"]["free_used"] == 1


def test_mobile_reviewed_alternatives(client, app):
    book, ids = drafts(client, app)
    client.post(BATCH, data=dict(question_id=ids, confirm_review="1"))
    client.post(f"/admin/drive/books/{book}/review", data=dict(
        approve_current_edition="1", publication_status="published",
        edition_source_url="https://pectaa.edu.pk/curriculum-compliance/"))
    draft = client.post("/api/v1/papers", json=dict(
        level="9", subject="Mathematics", mcq_count=1, short_count=0, long_count=0)).json
    path = "/api/v1/documents/" + draft["public_id"]
    choices = client.get(path + "/alternatives?kind=mcq").json["choices"]
    assert len(choices) == 2 and set(choices[0]) == {"id", "text"}
    selection = dict(kind="mcq", index=0, expected_revision=draft["revision"])
    assert client.post(path + "/replace", json=dict(selection, question_id=-1)).status_code == 400
    result = client.post(path + "/replace", json=dict(selection, question_id=choices[0]["id"]))
    assert result.json["paper"]["mcqs"][0]["text"] == choices[0]["text"]

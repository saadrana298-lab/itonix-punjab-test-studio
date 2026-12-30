"""Android contract using a plain client without test-only CSRF injection."""

AUTH = "/api/v1/auth/"
LOGIN = {"email": "mobile@example.test", "password": "Example-passphrase-123"}
SIGNUP = dict(LOGIN, name="Mobile Teacher", confirm_password=LOGIN["password"])


def csrf(response):
    assert response.headers["Cache-Control"] == "no-store"
    return {"X-CSRF-Token": response.json["csrf_token"]}


def test_mobile_session_lifecycle(app):
    client = app.test_client()
    initial = client.get(AUTH + "session")
    assert initial.json["authenticated"] is False
    headers = csrf(initial)
    assert client.post(AUTH + "signup", json=SIGNUP).status_code == 400
    registered = client.post(AUTH + "signup", json=SIGNUP, headers=headers)
    assert registered.status_code == 201
    assert registered.json["authenticated"] is True
    assert csrf(registered) != headers
    assert client.post(AUTH + "signout", headers=headers).status_code == 400
    stale = app.test_client()
    stale.set_cookie("session", client.get_cookie("session").value)
    assert client.post(AUTH + "signout", headers=csrf(registered)).status_code == 204
    assert stale.get("/api/v1/me").status_code == 401
    headers = csrf(client.get(AUTH + "session"))
    for body, status in [(dict(LOGIN, password=[]), 400), (dict(LOGIN, password="wrong"), 401)]:
        response = client.post(AUTH + "signin", json=body, headers=headers)
        assert response.status_code == status and response.json["error"]
    login = client.post(AUTH + "signin", json=LOGIN, headers=headers)
    assert login.status_code == 200 and csrf(login) != headers
    assert client.get("/api/v1/me").json["user"]["email"] == LOGIN["email"]


def test_mobile_paper_and_quota(app):
    client = app.test_client()
    headers = csrf(client.get(AUTH + "session"))
    headers = csrf(client.post(AUTH + "signup", json=SIGNUP, headers=headers))
    before = client.get("/api/v1/me").json["entitlement"]["free_remaining"]
    headers["Idempotency-Key"] = "mobile-test-paper-request"
    body = dict(level="12", subject="Mathematics", mcq_count=5, short_count=0, long_count=0)
    paper = client.post("/api/v1/papers", json=body, headers=headers)
    assert paper.status_code == 200, paper.json
    replay = client.post("/api/v1/papers", json=body, headers=headers)
    assert replay.json["public_id"] == paper.json["public_id"]
    assert client.get("/api/v1/me").json["entitlement"]["free_remaining"] == before - 1
    path = "/api/v1/documents/" + paper.json["public_id"] + "/paper.pdf"
    pdf = client.get(path)
    assert pdf.mimetype == "application/pdf" and pdf.data.startswith(b"%PDF-")
    other = app.test_client()
    assert other.get(path).status_code == 401
    second = other.post(AUTH + "signup", json=dict(SIGNUP, email="other@example.test"),
                        headers=csrf(other.get(AUTH + "session")))
    assert second.status_code == 201
    assert other.get(path).status_code == 404


def test_mobile_auth_shares_web_throttle(app):
    client = app.test_client()
    headers = csrf(client.get(AUTH + "session"))
    for _ in range(20):
        assert client.post("/signup", data={}, headers=headers).status_code == 400
    denied = client.post(AUTH + "signin", json=LOGIN, headers=headers)
    assert denied.status_code == 429 and denied.json["error"]


def test_mobile_generation_denied_when_quota_exhausted(app, monkeypatch):
    from punjab_test_studio.web import billing

    monkeypatch.setattr(billing, "FREE_CYCLE_LIMIT", 0)
    client = app.test_client()
    headers = csrf(client.get(AUTH + "session"))
    headers = csrf(client.post(AUTH + "signup", json=SIGNUP, headers=headers))
    denied = client.post("/api/v1/papers", json={"level": "9", "subject": "Physics"},
                         headers=headers)
    assert denied.status_code == 402
    assert denied.json["entitlement"]["free_remaining"] == 0
    assert client.get("/api/v1/documents").json["documents"] == []


def _reviewed_mobile_draft(client, app):
    from flask.testing import FlaskClient
    from test_question_availability import BATCH, drafts

    book, ids = drafts(client, app, kinds=("mcq",))
    client.post(BATCH, data=dict(question_id=ids, confirm_review="1"))
    client.post(f"/admin/drive/books/{book}/review", data=dict(
        approve_current_edition="1", publication_status="published",
        edition_source_url="https://pectaa.edu.pk/curriculum-compliance/"))
    owner = FlaskClient(app)
    headers = csrf(owner.post(AUTH + "signup", json=SIGNUP, headers=csrf(owner.get(AUTH + "session"))))
    result = owner.post("/api/v1/papers", headers=headers, json=dict(
        level="9", subject="Mathematics", mcq_count=1, short_count=0, long_count=0))
    assert result.status_code == 200, result.json
    path = "/api/v1/documents/" + result.json["public_id"]
    choices = owner.get(path + "/alternatives?kind=mcq").json["choices"]
    assert len(choices) == 2
    selection = dict(kind="mcq", index=0, expected_revision=result.json["revision"],
                     question_id=choices[0]["id"])
    return owner, headers, path, selection


def test_mobile_alternatives_are_private(client, app):
    from flask.testing import FlaskClient

    owner, _, path, selection = _reviewed_mobile_draft(client, app)
    other = FlaskClient(app)
    choices = path + "/alternatives?kind=mcq"
    assert other.get(choices).status_code == 401
    assert other.post(path + "/replace", json=selection).status_code == 401
    registered = other.post(AUTH + "signup", json=dict(SIGNUP, email="other@example.test"),
                            headers=csrf(other.get(AUTH + "session")))
    assert registered.status_code == 201
    assert other.get(choices).status_code == 404
    assert other.post(path + "/replace", json=selection, headers=csrf(registered)).status_code == 404
    assert owner.get(path).json["document"]["replace_count"] == 0


def test_mobile_rechecks_choice_after_review_withdrawn(client, app):
    from punjab_test_studio.web.database import db

    owner, headers, path, selection = _reviewed_mobile_draft(client, app)
    before = owner.get(path).json
    with app.app_context(), db().transaction():
        db().execute("UPDATE questions SET review_status='draft' WHERE id=?", (selection["question_id"],))
    for invalid in (selection["question_id"], True, str(selection["question_id"])):
        rejected = owner.post(path + "/replace", headers=headers, json=dict(selection, question_id=invalid))
        assert rejected.status_code == 400
    assert owner.get(path).json == before
    choices = owner.get(path + "/alternatives?kind=mcq").json["choices"]
    assert len(choices) == 1 and choices[0]["id"] != selection["question_id"]
    valid = dict(selection, question_id=choices[0]["id"])
    assert owner.post(path + "/replace", headers=headers, json=valid).status_code == 200
    assert owner.post(path + "/replace", headers=headers, json=valid).status_code == 409
    assert owner.get(path).json["document"]["replace_count"] == 1

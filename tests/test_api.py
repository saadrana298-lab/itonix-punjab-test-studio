"""API tests: the JSON surface used by the web form and integrators."""


def test_health(client):
    body = client.get("/api/v1/health").get_json()
    assert body["status"] == "ok"
    assert body["service"] == "punjab-test-studio"


def test_levels_include_cambridge_and_punjab(client):
    levels = client.get("/api/v1/levels").get_json()["levels"]
    assert len(levels) == 9
    by_id = {item["id"]: item for item in levels}
    assert by_id["alevel"]["boards"] == ["Cambridge Assessment (CAIE)"]
    assert "Lahore Board" in by_id["9"]["boards"]


def test_subjects_and_chapters(client):
    body = client.get("/api/v1/subjects?level=ics1").get_json()
    assert "Statistics" in body["subjects"]
    body = client.get(
        "/api/v1/chapters?level=9&subject=Physics").get_json()
    assert body["chapters"]


def test_subjects_unknown_level_is_400(client):
    assert client.get("/api/v1/subjects?level=99").status_code == 400


def test_create_paper_only_mcqs(client):
    resp = client.post("/api/v1/papers", json={
        "level": "12", "subject": "Mathematics",
        "mcq_count": 25, "short_count": 0, "long_count": 0})
    assert resp.status_code == 200
    body = resp.get_json()
    assert len(body["paper"]["mcqs"]) == 25
    assert body["paper"]["marks"] == 25
    assert "SECTION A" in body["paper_text"]
    assert body["paper"]["mcqs"][0]["answer"] in body["answer_key"]


def test_create_paper_validation(client):
    resp = client.post("/api/v1/papers", json={
        "level": "9", "subject": "Mathematics", "mcq_count": 500})
    assert resp.status_code == 400
    resp = client.post("/api/v1/papers", json={
        "level": "alevel", "subject": "Urdu"})
    assert resp.status_code == 400


def test_saved_round_trip(client):
    paper = client.post("/api/v1/papers", json={
        "level": "9", "subject": "Physics", "mcq_count": 2,
        "short_count": 0, "long_count": 0}).get_json()["paper"]
    assert client.post("/api/v1/saved",
                       json={"paper": paper}).status_code == 201
    saved = client.get("/api/v1/saved").get_json()["saved"]
    assert len(saved) == 1
    assert client.delete("/api/v1/saved/0").status_code == 200
    assert client.get("/api/v1/saved").get_json()["saved"] == []
    assert client.delete("/api/v1/saved/3").status_code == 404

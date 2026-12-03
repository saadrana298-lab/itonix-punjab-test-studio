"""Web page tests: form, generation flow, downloads, saved library."""


def test_home_page_shows_form(client):
    html = client.get("/").get_data(as_text=True)
    assert "Generate Test Paper" in html
    assert "Class 9" in html and "A Level" in html


def test_generate_flow_and_downloads(client):
    resp = client.post("/generate", data={
        "level": "9", "subject": "Mathematics",
        "mcq_count": "5", "short_count": "5", "long_count": "2",
        "mcq_marks": "1", "short_marks": "2", "long_marks": "5",
        "school": "Test School", "title": "Unit Test",
        "board": "Lahore Board", "medium": "English Medium",
        "time_allowed": "60", "passing": "40"})
    assert resp.status_code == 302
    page = client.get(resp.headers["Location"])
    html = page.get_data(as_text=True)
    assert "TEST SCHOOL" in html
    assert "SECTION A" in html

    token = resp.headers["Location"].rstrip("/").split("/")[-1]
    text = client.get("/paper/%s/paper.txt" % token)
    assert text.status_code == 200
    assert "attachment" in text.headers["Content-Disposition"]
    key = client.get("/paper/%s/key.txt" % token)
    assert "ANSWER KEY" in key.get_data(as_text=True)


def test_saved_page_flow(client):
    resp = client.post("/generate", data={
        "level": "10", "subject": "Physics", "mcq_count": "2",
        "short_count": "0", "long_count": "0", "mcq_marks": "1",
        "short_marks": "2", "long_marks": "5", "time_allowed": "30",
        "passing": "40"})
    token = resp.headers["Location"].rstrip("/").split("/")[-1]
    assert client.post("/paper/%s/save" % token).status_code == 302
    html = client.get("/saved").get_data(as_text=True)
    assert "Physics" in html
    assert client.post("/saved/0/delete").status_code == 302
    assert "No saved tests yet" in client.get(
        "/saved").get_data(as_text=True)


def test_unknown_paper_token_is_404(client):
    assert client.get("/paper/deadbeef").status_code == 404


def test_paper_link_survives_restart(client):
    """Tokens are stateless, so a fresh server (empty cache) — or another
    worker process — rebuilds exactly the same paper."""
    from punjab_test_studio.web import routes
    resp = client.post("/generate", data={
        "level": "9", "subject": "Physics", "mcq_count": "5",
        "short_count": "3", "long_count": "1"})
    url = resp.headers["Location"]
    first = client.get(url).get_data(as_text=True)
    routes._PAPERS.clear()
    second = client.get(url)
    assert second.status_code == 200
    assert second.get_data(as_text=True) == first


def test_bad_form_value_shows_friendly_400(client):
    resp = client.post("/generate", data={
        "level": "9", "subject": "Mathematics", "mcq_count": "abc"})
    assert resp.status_code == 400
    assert "Something in the form" in resp.get_data(as_text=True)

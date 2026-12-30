URL = "/api/v1/board-drafts"


def test_board_draft_lifecycle(client, app):
    data = dict(title="Test", paper=dict(subject="Physics", lang="urdu", rows=[
        dict(id="1", question="سوال", answer="جواب", locked=True)]))
    assert client.post(URL, json=data, headers={"X-CSRF-Token":"invalid"}).status_code in (400,403)
    assert client.post(URL, json=dict(data,title="")).status_code == 400
    created = client.post(URL, json=data)
    assert created.status_code == 201
    path = URL + "/" + created.json["id"]
    assert client.get(path).json["paper"]["rows"] == data["paper"]["rows"]
    data["revision"] = 1
    assert client.put(path, json=data).json["revision"] == 2
    assert client.put(path, json=data).status_code == 409
    assert client.delete(path+"?revision=1").status_code == 409
    other = app.test_client()
    assert other.get(path).status_code in (401,302)
    other.get("/signup")
    other.post("/signup", data=dict(name="Second",email="other@example.test",
               password="Testing-passphrase-123",confirm_password="Testing-passphrase-123"))
    other.get("/")
    assert other.get(path).status_code == 404
    assert other.put(path,json=data).status_code == 404
    assert other.delete(path+"?revision=2").status_code == 409
    assert client.delete(path+"?revision=2").status_code == 204
    assert client.get(path).status_code == 404


def test_admin_coverage(client,app):
    page = client.get('/admin/coverage')
    assert page.status_code == 200
    assert b'Chapter coverage' in page.data
    assert app.test_client().get('/admin/coverage').status_code in (302,401,403)

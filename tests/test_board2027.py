import base64
import gzip

from flask.testing import FlaskClient


def test_board_builder(client, monkeypatch):
    key = "ITONIX_SSC_2027_PRACTICE_V1"
    monkeypatch.delenv(key, raising=False)
    assert client.get("/patterns/grade-10-2027.json").status_code == 404
    example = gzip.compress(b'{"data":[{"id":"sample"}]}')
    monkeypatch.setenv(key, base64.b64encode(example).decode("ascii"))
    page = client.get("/patterns")
    assert page.status_code == 200
    assert b"board2027.html" in page.data
    for extension in ["html", "js", "css"]:
        response = client.get("/static/board2027." + extension)
        assert response.status_code == 200
    bank = client.get("/patterns/grade-10-2027.json")
    assert bank.status_code == 200
    assert bank.json["data"] == [{"id": "sample"}]
    assert "no-store" in bank.headers["Cache-Control"]
    assert FlaskClient(client.application).get("/patterns/grade-10-2027.json").status_code in (302, 401, 403)

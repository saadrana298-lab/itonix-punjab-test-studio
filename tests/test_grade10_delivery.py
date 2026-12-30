"""Isolated regression tests for /patterns/grade-10-2027.json delivery."""

import base64
import gzip
import json

import pytest


def _encode_pattern(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return base64.b64encode(gzip.compress(raw)).decode("ascii")


@pytest.fixture()
def synthetic_pattern():
    return {
        "title": "Grade 10 Pattern 2027",
        "title_ur": "جماعت دہم پیٹرن 2027",
        "data": [
            {
                "id": "sample-1", "subject": "Physics", "state": "Practice",
                "kind": "short", "unit": 10,
                "en": {"question": "Name a force.", "answer": "Friction"},
                "urdu": {"question": "کسی قوت کا نام لکھیں۔", "answer": "رگڑ"},
            },
        ],
    }


def test_grade10_pattern_authenticated_response_and_no_store(
    client, monkeypatch, synthetic_pattern
):
    encoded = _encode_pattern(synthetic_pattern)
    monkeypatch.setenv("ITONIX_SSC_2027_PRACTICE_V1", encoded)

    resp = client.get("/patterns/grade-10-2027.json")
    assert resp.status_code == 200
    assert "no-store" in (resp.headers.get("Cache-Control") or "").lower()
    data = resp.get_json()
    assert data == synthetic_pattern
    assert data["data"][0]["urdu"]["answer"] == "رگڑ"
    assert "public" not in resp.headers["Cache-Control"].lower()


def test_grade10_pattern_missing_env_returns_error(client, monkeypatch):
    monkeypatch.delenv("ITONIX_SSC_2027_PRACTICE_V1", raising=False)

    resp = client.get("/patterns/grade-10-2027.json")
    assert resp.status_code == 404
    assert "no-store" in (resp.headers.get("Cache-Control") or "").lower()


def test_grade10_pattern_anonymous_denial_without_leakage(
    app, monkeypatch, synthetic_pattern
):
    encoded = _encode_pattern(synthetic_pattern)
    monkeypatch.setenv("ITONIX_SSC_2027_PRACTICE_V1", encoded)

    anon_client = app.test_client()
    resp = anon_client.get("/patterns/grade-10-2027.json")
    assert resp.status_code in (302, 401, 403)
    body = resp.get_data(as_text=True)
    assert "Grade 10 Pattern 2027" not in body
    assert "جماعت دہم پیٹرن 2027" not in body
    assert "رگڑ" not in body

import hashlib
import json
import pytest
from scripts.practice_hash import mismatches


def _h(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()


def test_mismatches_ok():
    bank = [{"id": "1", "a": 1}, {"id": "2", "b": 2}]
    ev = [{"id": "1", "content_hash": _h(bank[0])}, {"id": "2", "content_hash": _h(bank[1])}]
    assert mismatches(bank, ev) == []


def test_mismatches_missing_and_bad_hash():
    bank = [{"id": "1", "a": 1}, {"id": "2", "b": 2}, {"id": "3", "c": 3}]
    ev = [{"id": "1", "content_hash": _h(bank[0])}, {"id": "2", "content_hash": "bad"}]
    assert mismatches(bank, ev) == ["2", "3"]


def test_mismatches_duplicate_evidence():
    bank = [{"id": "1", "a": 1}]
    ev = [{"id": "1", "content_hash": _h(bank[0])}, {"id": "1", "content_hash": _h(bank[0])}]
    with pytest.raises(ValueError):
        mismatches(bank, ev)

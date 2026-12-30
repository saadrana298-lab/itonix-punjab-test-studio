from scripts.practice_missing import affected


def test_affected():
    rows = [
        {"id": 1, "en": {"sha256": "a", "pdf": 2}},
        {"id": 2, "urdu": {"sha256": "b", "pdf": [3, 5]}},
        {"id": 3, "en": {"sha256": "a", "pdf": 4}, "urdu": {"sha256": "b", "pdf": 1}},
        {"id": 4},
        {"id": 5, "en": {"sha256": "c", "pdf": [1, 2]}},
    ]
    missing = {"a": {2}, "b": {4, 6}}
    assert affected(rows, missing) == [1, 2]

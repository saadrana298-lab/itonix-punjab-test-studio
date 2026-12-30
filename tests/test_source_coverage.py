from scripts.source_coverage import coverage


def test_coverage_filters_and_sorts():
    records = [
        {"id": "a", "pages": [5, 2, 5, 1]},
        {"id": "b", "pages": [3, 4]},
        {"id": "c", "pages": []},
    ]
    assert coverage(records, {1, 5, 9}) == {"a": [1, 5]}


def test_coverage_empty_inputs():
    assert coverage([], {1, 2}) == {}
    assert coverage([{"id": "a", "pages": [1]}], set()) == {}

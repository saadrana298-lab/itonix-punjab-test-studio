"""Storage tests: the saved-tests library round-trip."""

from punjab_test_studio.core import generate_paper
from punjab_test_studio.core.storage import (delete_saved, read_saved,
                                             save_test, write_saved)


def test_round_trip(tmp_path):
    path = str(tmp_path / "saved.json")
    assert read_saved(path) == []
    paper = generate_paper("9", "Mathematics", mcq_count=2,
                           short_count=0, long_count=0)
    save_test(paper, path)
    items = read_saved(path)
    assert len(items) == 1
    assert items[0]["subject"] == "Mathematics"
    removed = delete_saved(0, path)
    assert removed["subject"] == "Mathematics"
    assert read_saved(path) == []


def test_write_saved_creates_directories(tmp_path):
    path = str(tmp_path / "deep" / "saved.json")
    write_saved([], path)
    assert read_saved(path) == []

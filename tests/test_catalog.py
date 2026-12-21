"""Catalogue tests: levels, boards, subjects and chapters."""

from punjab_test_studio.core import (boards_for, chapters_of,
                                     is_cambridge, level_label,
                                     subjects_of)
from punjab_test_studio.core.constants import LEVEL_ORDER

EXPECTED_LEVELS = ["9", "10", "11", "12", "ics1", "ics2",
                   "olevel", "igcse", "alevel"]


def test_all_nine_levels_present():
    assert LEVEL_ORDER == EXPECTED_LEVELS


def test_level_labels():
    assert level_label("9") == "Class 9"
    assert level_label("ics1") == "ICS Part 1"
    assert level_label("alevel") == "A Level"


def test_cambridge_levels_use_caie_board():
    for level in ("olevel", "igcse", "alevel"):
        assert is_cambridge(level)
        assert boards_for(level) == ["Cambridge Assessment (CAIE)"]


def test_punjab_levels_use_punjab_boards():
    for level in ("9", "10", "11", "12", "ics1", "ics2"):
        assert not is_cambridge(level)
        assert "Lahore Board" in boards_for(level)


def test_every_level_has_subjects_and_chapters():
    for level in LEVEL_ORDER:
        subjects = subjects_of(level)
        assert subjects, level
        for subject in subjects:
            assert chapters_of(level, subject), (level, subject)


def test_ics_has_statistics():
    assert "Statistics" in subjects_of("ics1")
    assert "Statistics" in subjects_of("ics2")

def test_grade_nine_computer_science_pectaa_2026_catalog_agrees():
    import json
    from pathlib import Path
    from punjab_test_studio.core.catalog import chapters_of

    data = Path(__file__).resolve().parents[1] / "src/punjab_test_studio/data"
    books = json.loads((data / "books.json").read_bytes())
    book = next(item for item in books if item["id"] == "9-computer-science")
    chapters = chapters_of("9", "Computer Science")
    assert book["chapters"] == chapters
    assert len(set(chapters)) == len(chapters) == 9
    assert chapters[0] == "Introduction to Computational Systems"
    assert chapters[4] == "Web Development with HTML, CSS, and JavaScript"
    assert chapters[-1] == "Entrepreneurship in Digital Age"

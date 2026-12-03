"""Engine tests: presets, marks maths and questions-only rendering."""

import pytest

from punjab_test_studio.core import (generate_paper, key_text,
                                     paper_text)
from punjab_test_studio.core.constants import PRESETS


def test_only_mcqs_preset():
    mcq, short, long_ = PRESETS["mcq"]
    paper = generate_paper("12", "Mathematics", mcq_count=mcq,
                           short_count=short, long_count=long_)
    assert len(paper["mcqs"]) == 25
    assert paper["shorts"] == [] and paper["longs"] == []
    assert paper["marks"] == 25


def test_only_short_preset():
    mcq, short, long_ = PRESETS["short"]
    paper = generate_paper("10", "Physics", mcq_count=mcq,
                           short_count=short, long_count=long_)
    assert paper["mcqs"] == [] and paper["longs"] == []
    assert len(paper["shorts"]) == 25
    assert paper["marks"] == 50


def test_only_long_preset():
    mcq, short, long_ = PRESETS["long"]
    paper = generate_paper("olevel", "Chemistry", mcq_count=mcq,
                           short_count=short, long_count=long_)
    assert paper["mcqs"] == [] and paper["shorts"] == []
    assert len(paper["longs"]) == 8
    assert paper["marks"] == 40


def test_total_marks_add_up():
    paper = generate_paper("9", "Biology", mcq_count=10, mcq_marks=1,
                           short_count=10, short_marks=2,
                           long_count=3, long_marks=5)
    assert paper["marks"] == 10 * 1 + 10 * 2 + 3 * 5


def test_paper_is_questions_only():
    paper = generate_paper("9", "Physics", mcq_count=5,
                           short_count=5, long_count=2)
    text = paper_text(paper)
    assert "Answer:" not in text
    for line in text.splitlines():
        stripped = line.strip()
        assert not (stripped and set(stripped) <= set("_ ")), line


def test_answer_key_is_separate_and_matches():
    paper = generate_paper("9", "Physics", mcq_count=5,
                           short_count=0, long_count=0)
    key = key_text(paper)
    for mcq in paper["mcqs"]:
        assert mcq["answer"] in key


def test_unknown_level_and_subject_raise():
    with pytest.raises(ValueError):
        generate_paper("99", "Mathematics")
    with pytest.raises(ValueError):
        generate_paper("alevel", "Urdu")

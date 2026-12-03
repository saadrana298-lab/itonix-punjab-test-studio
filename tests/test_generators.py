"""Generator tests: the bank must always fill the requested counts,
with valid MCQ answers — this is the 'unlimited bank' guarantee."""

import pytest

from punjab_test_studio.core import generate_paper, subjects_of
from punjab_test_studio.core.constants import LEVEL_ORDER


@pytest.mark.parametrize("level", LEVEL_ORDER)
def test_full_counts_for_every_subject(level):
    for subject in subjects_of(level):
        paper = generate_paper(level, subject, mcq_count=25,
                               short_count=25, long_count=8)
        assert len(paper["mcqs"]) == 25, (level, subject)
        assert len(paper["shorts"]) == 25, (level, subject)
        assert len(paper["longs"]) == 8, (level, subject)


def test_mcq_answers_are_among_the_options():
    for level in LEVEL_ORDER:
        paper = generate_paper(level, "Mathematics", mcq_count=25,
                               short_count=0, long_count=0)
        for mcq in paper["mcqs"]:
            assert mcq["answer"] in mcq["options"]


def test_no_duplicate_questions_in_a_paper():
    paper = generate_paper("9", "Mathematics", mcq_count=25,
                           short_count=25, long_count=8)
    texts = [q["text"] for q in paper["mcqs"]]
    assert len(texts) == len(set(texts))
    assert len(paper["shorts"]) == len(set(paper["shorts"]))
    assert len(paper["longs"]) == len(set(paper["longs"]))


def test_maths_questions_are_problems_not_definitions():
    paper = generate_paper("9", "Mathematics", mcq_count=25,
                           short_count=25, long_count=8)
    joined = " ".join(q["text"] for q in paper["mcqs"])
    assert any(ch.isdigit() for ch in joined)

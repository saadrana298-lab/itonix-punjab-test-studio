import sys

import pytest

_PARTS = __file__.replace("\\", "/").rsplit("/", 2)
sys.path.insert(0, _PARTS[0] if len(_PARTS) == 3 else ".")

from scripts.page_candidates import rank


def test_idf_weighted_coverage_orders_rare_terms_higher():
    pages = {
        1: "cell osmosis overview",
        2: "cell membrane structure",
        3: "cell membrane transport",
        4: "cell division notes",
    }
    result = rank("cell membrane osmosis", pages)
    assert [p for p, _ in result] == [1, 2, 3]
    assert result[0][1] > result[1][1] > 0.0
    assert result[1][1] == pytest.approx(result[2][1])


def test_full_coverage_scores_one_and_ignores_term_repetition():
    pages = {
        10: "momentum impulse impulse impulse",
        20: "momentum conservation impulse",
    }
    result = rank("momentum impulse conservation", pages)
    assert result[0] == (20, pytest.approx(1.0))
    assert result[1][0] == 10 and 0.0 < result[1][1] < 1.0


def test_requires_two_distinct_non_stopwords():
    pages = {
        1: "photosynthesis and the photosynthesis in plants",
        2: "photosynthesis in the leaf",
    }
    assert rank("the photosynthesis and photosynthesis", pages) == []
    assert rank("the photosynthesis in leaf", pages) == [(2, pytest.approx(1.0))]


def test_preserves_numeric_signs_without_false_hyphen_signs():
    pages = {
        1: "charge value is -5 coulomb",
        2: "charge value is +5 coulomb",
        3: "charge value is 5 in chapter-5",
    }
    assert [p for p, _ in rank("charge is -5", pages)] == [1]
    assert [p for p, _ in rank("charge is +5", pages)] == [2]
    assert [p for p, _ in rank("charge is 5", pages)] == [3]


def test_normalizes_urdu_diacritics_and_stopwords():
    pages = {
        4: "قوت اور حرکت کے قوانین",
        5: "قُوَّت کا مفہوم",
        6: "حَرَکَت اور رفتار",
    }
    assert [p for p, _ in rank("قُوَّت اور حَرَكَت", pages)] == [4]
    assert rank("قوت اور کے", pages) == []


def test_limit_tie_breaking_and_empty_inputs():
    pages = {i: "vector scalar quantity" for i in (8, 3, 5, 1)}
    assert [p for p, _ in rank("vector scalar", pages)] == [1, 3, 5]
    assert [p for p, _ in rank("vector scalar", pages, limit=2)] == [1, 3]
    assert rank("vector scalar", pages, limit=0) == []
    assert rank("", pages) == []
    assert rank("vector scalar", {}) == []


def test_ignore_damaged_ocr_and_viewer_responses_without_reindexing():
    pages = {
        1: "vector scalar\x00",
        2: "vector scalar \ufffd\ufffd",
        3: "  <!DOCTYPE html>vector scalar",
        4: "\n}catch(e){_._DumpException(e)} vector scalar",
        5: "vector scalar",
    }
    assert rank("vector scalar", pages) == [(5, 1.0)]

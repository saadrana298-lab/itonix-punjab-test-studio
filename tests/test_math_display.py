"""Tests for PDF plain-text math display in English and Urdu/Bilingual papers."""
from copy import deepcopy

import pymupdf
import pytest

from punjab_test_studio.web.pdf_export import format_math_display, format_question_html, paper_pdf


def test_science_and_set_symbols_survive_pdf_export():
    paper = _sample_paper()
    paper["shorts"] = ["Compare x − 1 ≤ y and x ∈ A ∩ B. Evaluate ∑ and √(9)."]
    paper["mcqs"][0]["options"] = ["A ∪ B", "p ∧ q", "p ∨ q", "p ↔ q"]
    paper["longs"] = ["Compare →, ∠, ≈, ≠ and ≥."]
    text = _extract_pdf_text(paper)
    assert "\x00" not in text
    assert set("→↔∈∑−√∠∧∨∩∪≈≠≤≥") <= set(text)


def _extract_pdf_text(paper: dict) -> str:
    with pymupdf.open(stream=paper_pdf(paper), filetype="pdf") as doc:
        return "\n".join(page.get_text() for page in doc)


def _sample_paper(medium: str = "English Medium", subject: str = "Mathematics") -> dict:
    return {
        "school": "ITONIX Test Studio",
        "title": "Unit 12/03/2026 Review",
        "cls": "9",
        "clsLabel": "Class 9",
        "board": "Lahore Board",
        "subject": subject,
        "medium": medium,
        "time": 60,
        "passing": 40,
        "show_marking_table": False,
        "mcqs": [
            {
                "text": "Evaluate sqrt(49) + 12 / 3 and x^2 when x < 5 & x > 1.",
                "options": ["sqrt(49)", "12 / 3", "x^2 + (a + b)^2", "3/4 on 12/03/2026"],
                "answer": "sqrt(49)",
                "marks": 1,
            }
        ],
        "shorts": [
            "Simplify (12 / 3) + sqrt(81) + 5^2; keep true / false and and / or and 1/2 unchanged."
        ],
        "longs": [
            "On 14/08/1947, compare speed / velocity, 3/4, and compute (x + 1)^2 + 24 / 6 + sqrt(64)."
        ],
        "mcqMarks": 1,
        "shortMarks": 2,
        "longMarks": 5,
        "marks": 8,
    }


def test_format_math_display_converts_targeted_tokens_only():
    assert format_math_display("sqrt(49)") == "√(49)"
    assert format_math_display("12 / 3") == "12 ÷ 3"
    assert format_math_display("x^2 and (a + b)^2 and 3^3") == "x² and (a + b)² and 3³"
    assert format_math_display("x^2 / 3 and (a + b) / 2 and sqrt(49) / 7") == "x² ÷ 3 and (a + b) ÷ 2 and √(49) ÷ 7"


@pytest.mark.parametrize(
    "unchanged",
    [
        "12/03/2026",
        "12 / 03 / 2026",
        "2026 / 12 / 17",
        "3/4 and 1/2 and x/y",
        "true / false",
        "speed / velocity",
        "either / or",
        "mysqrt(49)",
        "x^2^3",
        "2^1.5",
    ],
)
def test_format_math_display_avoids_dates_fractions_and_prose(unchanged):
    assert format_math_display(unchanged) == unchanged


def test_format_question_html_escapes_and_isolates_urdu_ltr_runs():
    html = format_question_html("مقدار sqrt(49) اور 12 / 3 اور x^2 < y معلوم کریں۔")
    assert "√(49)" in html
    assert "12 ÷ 3" in html
    assert "x²" in html
    assert "&lt;" in html
    assert '<span class="ltr">' in html


@pytest.mark.parametrize("subject", ["Mathematics", "Physics"])
def test_english_pdf_renders_math_and_preserves_stored_paper(subject):
    paper = _sample_paper(medium="English Medium", subject=subject)
    original = deepcopy(paper)

    text = _extract_pdf_text(paper)

    assert paper == original
    assert "√(49)" in text
    assert "12 ÷ 3" in text
    assert "x²" in text
    assert "(a + b)²" in text
    assert "5²" in text
    assert "24 ÷ 6" in text
    assert "√(64)" in text
    assert "x < 5 & x > 1" in text
    assert "3/4" in text
    assert "1/2" in text
    assert "12/03/2026" in text
    assert "14/08/1947" in text
    assert "true / false" in text
    assert "speed / velocity" in text


@pytest.mark.parametrize("medium", ["Urdu Medium", "Bilingual"])
def test_urdu_and_bilingual_pdf_renders_math_and_preserves_stored_paper(medium):
    paper = _sample_paper(medium=medium, subject="ریاضی")
    paper["mcqs"] = [
        {
            "text": "درج ذیل میں sqrt(49) + 12 / 3 اور x^2 کی قیمت بتائیں جبکہ x < 9 & x > 1:",
            "options": ["sqrt(49)", "12 / 3", "(a + b)^2", "3/4 مورخہ 12/03/2026"],
            "answer": "sqrt(49)",
            "marks": 1,
        }
    ]
    paper["shorts"] = ["مختصر کریں: (12 / 3) + sqrt(81) + 5^2 اور true / false یا 1/2 برقرار رکھیں۔"]
    paper["longs"] = ["تاریخ 14/08/1947 اور speed / velocity بدلے بغیر (x + 1)^2 + 24 / 6 + sqrt(64) حل کریں۔"]
    original = deepcopy(paper)

    text = _extract_pdf_text(paper)

    assert paper == original
    assert "√(49)" in text
    assert "12 ÷ 3" in text
    assert "x²" in text
    assert "(a + b)²" in text
    assert "5²" in text
    assert "24 ÷ 6" in text
    assert "√(64)" in text
    assert "3/4" in text
    assert "1/2" in text
    assert "12/03/2026" in text
    assert "14/08/1947" in text
    assert "true / false" in text
    assert "speed / velocity" in text


def test_numeric_expression_after_urdu_prompt_keeps_reading_order():
    paper = _sample_paper(medium="Urdu Medium", subject="ریاضی")
    paper["shorts"] = ["حل کریں: sqrt(49) + 12 / 3 + 5^2"]
    assert "√(49) + 12 ÷ 3 + 5²" in _extract_pdf_text(paper)

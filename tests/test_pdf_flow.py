"""Regression tests for contiguous PDF sections and safe page boundaries."""
import pymupdf
import pytest

from punjab_test_studio.web.pdf_export import paper_pdf


def sample(n=2, short=2, medium="English Medium"):
    return dict(school="ITONIX Test Studio", title="Unit 1", cls="9", clsLabel="Class 9",
                board="Lahore Board", subject="Mathematics", medium=medium, time=90, passing=40,
                chapters=["Real Numbers"], show_marking_table=True,
                mcqs=[dict(text=f"MCQ{i} Find the value of 3^2.", options=["4", "6", "9", "12"],
                           answer="9", marks=1) for i in range(n)],
                shorts=[f"Short{i} Calculate x^2 for x = 3." for i in range(short)],
                longs=["Long0 Prove the identity using a diagram."],
                mcqMarks=1, shortMarks=2, longMarks=5, marks=n+short*2+5)


@pytest.mark.parametrize("medium", ["English Medium", "Urdu Medium", "Bilingual"])
def test_small_paper_keeps_sections_on_same_sheet(medium):
    with pymupdf.open(stream=paper_pdf(sample(1, 1, medium)), filetype="pdf") as doc:
        assert len(doc) == 1
        text = doc[0].get_text()
        assert all(label in text for label in ("MCQ0", "Short0", "Long0", "Obtained Marks", "SECTION C - LONG QUESTIONS"))


@pytest.mark.parametrize("n,short", [(0, 4), (5, 32), (6, 7), (10, 10), (14, 1), (18, 12)])
def test_section_starts_with_first_question(n, short):
    with pymupdf.open(stream=paper_pdf(sample(n, short)), filetype="pdf") as doc:
        pages = [p.get_text() for p in doc]
        for label, first in [("SECTION B", "Short0"), ("SECTION C", "Long0")]:
            section_pages = [p for p in pages if label in p]
            assert len(section_pages) == 1 and first in section_pages[0]
        if n == 10:
            assert len(pages) == 2 and "MCQ9" in pages[1] and "SECTION B" in pages[1]
        for i in range(n):
            assert sum(f"MCQ{i} " in p for p in pages) == 1

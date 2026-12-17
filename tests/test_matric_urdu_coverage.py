"""Synthetic selector coverage for the 58 chapters across the four Matric Urdu Medium banks."""

import pytest

from punjab_test_studio.core.catalog import chapters_of
from punjab_test_studio.web import questions_bank

# Published rows are keyed by exact chapter text, including Urdu diacritics.
# Renaming a chapter requires a matching review of the stored question tags.
BANKS = (
    (
        "9",
        "Mathematics",
        [
            "Real Numbers",
            "Logarithms",
            "Sets and Functions",
            "Factorization and Algebraic Manipulation",
            "Linear Equations and Inequalities",
            "Trigonometry",
            "Coordinate Geometry",
            "Logic",
            "Similar Figures",
            "Graphs of Functions",
            "Loci and Construction",
            "Information Handling",
            "Probability",
        ],
    ),
    (
        "9",
        "Chemistry",
        [
            "States of Matter and Phase Changes",
            "Atomic Structure",
            "Chemical Bonding",
            "Stoichiometry",
            "Energetics",
            "Equilibria",
            "Acid Base Chemistry",
            "Periodic Table and Periodicity",
            "Group Properties and Elements",
            "Environmental Chemistry",
            "Hydrocarbons",
            "Empirical Data Collection and Analysis",
            "Laboratory and Practical Skills",
        ],
    ),
    (
        "10",
        "Physics",
        [
            "Thermal Physics",
            "Transfer of Thermal Energy",
            "Waves",
            "Sound",
            "Light",
            "Electrostatics",
            "Electricity",
            "Electromagnetism",
            "Electromagnetic Induction and Electromagnetic Waves",
            "Electronics",
            "Atomic and Nuclear Physics",
            "Space and Environment",
        ],
    ),
    (
        "10",
        "Urdu",
        [
            "حمد",
            "نعت",
            "اخلاقِ نبوی ﷺ",
            "سر سید کا بچپن",
            "محسنِ محلہ",
            "کفارہ",
            "سویرے جو کل آنکھ میری کھلی",
            "دوستی کا پھل",
            "میرا گاؤں",
            "بابل کے کھنڈر",
            "اولڈ ایج ہوم",
            "کچھ ذریعۂ تعلیم کے باب میں",
            "آدمی نامہ",
            "نمودِ صبح",
            "خطاب بہ جوانانِ اسلام",
            "وغیرہ",
            "غزل ۔ مرزا اسد اللہ خان غالب",
            "غزل ۔ مومن خان مومن",
            "غزل ۔ حسرت موہانی",
            "غزل ۔ زہرا نگاہ",
        ],
    ),
)


def _build_synthetic_questions() -> list[dict]:
    rows = []
    qid = 0
    for level, subject, chapters in BANKS:
        for chapter in chapters:
            for kind, count in (("mcq", 2), ("short", 2), ("long", 1)):
                for n in range(1, count + 1):
                    qid += 1
                    rows.append({
                        "id": qid,
                        "level": level,
                        "subject": subject,
                        "chapter": chapter,
                        "medium": "Urdu Medium",
                        "textbook_edition": "2025",
                        "source_book_id": 1,
                        "source_page_ref": f"ص {n}",
                        "kind": kind,
                        "prompt_text": f"سوال {level} {subject} {chapter} {kind} {n}",
                        "options": ["الف", "ب", "ج", "د"] if kind == "mcq" else [],
                        "correct_answer": "الف" if kind == "mcq" else "",
                    })
    return rows


SYNTHETIC_QUESTIONS = _build_synthetic_questions()


@pytest.mark.parametrize(
    "level,subject,expected_chapters",
    BANKS,
    ids=["class9-math-13", "class9-chem-13", "class10-physics-12", "class10-urdu-20"],
)
def test_matric_urdu_medium_chapter_routing_and_shortages(monkeypatch, level, subject, expected_chapters):
    assert sum(len(chs) for _, _, chs in BANKS) == 58
    assert chapters_of(level, subject) == expected_chapters

    def fake_pool(*, level, subject, chapters=None, medium="English Medium", edition="", institute_id=None):
        wanted = set(chapters) if chapters is not None else None
        pool = {"mcq": [], "short": [], "long": []}
        for q in SYNTHETIC_QUESTIONS:
            if (
                q["level"] == level
                and q["subject"] == subject
                and (not medium or q["medium"] == medium)
                and (not edition or q["textbook_edition"] == edition)
                and (wanted is None or q["chapter"] in wanted)
            ):
                pool[q["kind"]].append({**q, "options": list(q["options"])})
        return pool

    monkeypatch.setattr(questions_bank, "query_reviewed_pool", fake_pool)

    diacritic_chapters = 0
    for chapter in expected_chapters:
        paper = questions_bank.generate_reviewed_paper(
            level=level,
            subject=subject,
            chapters=[chapter],
            medium="Urdu Medium",
            edition="2025",
            mcq_count=2,
            short_count=2,
            long_count=1,
        )
        assert paper["cls"] == level and paper["subject"] == subject
        assert paper["medium"] == "Urdu Medium" and paper["generation_mode"] == "reviewed_only"
        assert paper["chapters"] == [chapter]
        assert (len(paper["mcqs"]), len(paper["short_items"]), len(paper["long_items"])) == (2, 2, 1)
        items = paper["mcqs"] + paper["short_items"] + paper["long_items"]
        assert len({it["source_id"] for it in items}) == 5
        assert {it["chapter"] for it in items} == {chapter}
        assert all(q["answer"] == "الف" and set(q["options"]) == {"الف", "ب", "ج", "د"} for q in paper["mcqs"])

        with pytest.raises(questions_bank.ReviewedShortageError) as exc:
            questions_bank.generate_reviewed_paper(
                level=level,
                subject=subject,
                chapters=[chapter],
                medium="Urdu Medium",
                edition="2025",
                mcq_count=3,
                short_count=3,
                long_count=2,
            )
        assert exc.value.shortages == {
            "mcq": {"requested": 3, "available": 2, "missing": 1},
            "short": {"requested": 3, "available": 2, "missing": 1},
            "long": {"requested": 2, "available": 1, "missing": 1},
        }

        stripped = chapter.translate(str.maketrans("", "", "\u0650\u0654"))
        if stripped != chapter:
            diacritic_chapters += 1
            with pytest.raises(ValueError, match="Choose valid chapters"):
                questions_bank.generate_reviewed_paper(
                    level=level, subject=subject, chapters=[stripped], medium="Urdu Medium"
                )

    if subject == "Urdu":
        assert diacritic_chapters == 5

    with pytest.raises(questions_bank.ReviewedShortageError):
        questions_bank.generate_reviewed_paper(
            level=level,
            subject=subject,
            chapters=[expected_chapters[0]],
            medium="English Medium",
            mcq_count=1,
            short_count=0,
            long_count=0,
        )

    subset = expected_chapters[:5]
    combined = questions_bank.generate_reviewed_paper(
        level=level,
        subject=subject,
        chapters=subset,
        medium="Urdu Medium",
        edition="2025",
        mcq_count=10,
        short_count=10,
        long_count=3,
    )
    assert combined["chapters"] == subset
    assert (len(combined["mcqs"]), len(combined["short_items"]), len(combined["long_items"])) == (10, 10, 3)
    combined_items = combined["mcqs"] + combined["short_items"] + combined["long_items"]
    assert len({it["source_id"] for it in combined_items}) == 23
    assert {it["chapter"] for it in combined["mcqs"]} == set(subset)
    assert {it["chapter"] for it in combined["short_items"]} == set(subset)
    assert {it["chapter"] for it in combined_items} <= set(subset)
    assert {it["chapter"] for it in combined_items}.isdisjoint(expected_chapters[5:])

    with pytest.raises(questions_bank.ReviewedShortageError) as combined_exc:
        questions_bank.generate_reviewed_paper(
            level=level,
            subject=subject,
            chapters=subset,
            medium="Urdu Medium",
            edition="2025",
            mcq_count=11,
            short_count=10,
            long_count=3,
        )
    assert combined_exc.value.shortages == {"mcq": {"requested": 11, "available": 10, "missing": 1}}

    full = questions_bank.generate_reviewed_paper(
        level=level, subject=subject, medium="Urdu Medium", edition="2025"
    )
    assert full["chapters"] == expected_chapters
    assert (len(full["mcqs"]), len(full["short_items"]), len(full["long_items"])) == (10, 10, 3)
    assert {it["chapter"] for it in full["mcqs"] + full["short_items"] + full["long_items"]} <= set(expected_chapters)

    foreign = "Thermal Physics" if subject == "Mathematics" else "Real Numbers"
    for bad_chapters in ([foreign], [expected_chapters[0], foreign]):
        with pytest.raises(ValueError, match="Choose valid chapters"):
            questions_bank.generate_reviewed_paper(
                level=level, subject=subject, chapters=bad_chapters, medium="Urdu Medium"
            )

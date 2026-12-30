"""Synthetic acceptance tests for scripts/review_evidence.py (docs/PHASE2_QA.md)."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import review_evidence as rev


SYNTHETIC_EDITION = "Synthetic Physics Grade 9 (2026 Trial Edition)"
SYNTHETIC_CATALOG: dict[str, dict[str, Any]] = {
    SYNTHETIC_EDITION: {
        "subject": "Physics",
        "printed_pages": (1, 180),
        "pdf_pages": (1, 188),
        "allowed_scopes": [
            "Unit 2: Kinematics",
            "Unit 3: Dynamics",
        ],
        "excluded_scopes": [
            "Appendix X: Historical Notes",
        ],
        "excluded_printed_pages": {179, 180},
        "status": "approved",
    }
}


def _make_evidence(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "subject": "Physics",
        "edition": SYNTHETIC_EDITION,
        "printed_page": 42,
        "pdf_page": 48,
        "scope": "Unit 3: Dynamics",
        "passage": (
            "Net force equals mass multiplied by acceleration (F = m * a), "
            "measured in newtons (N)."
        ),
    }
    base.update(overrides)
    return base


def _make_paired_mcq(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "id": "SYN-PHY-001",
        "subject": "Physics",
        "objective": "compute_net_force_from_mass_and_acceleration",
        "kind": "mcq",
        "edition": SYNTHETIC_EDITION,
        "scope": "Unit 3: Dynamics",
        "translations": {
            "en": {
                "prompt": "Find the net force on a 2 kg toy cart accelerating at -3 m/s^2.",
                "options": ["-6 N", "6 N", "-5 N", "5 N"],
                "answer": "-6 N",
            },
            "ur": {
                "prompt": "-۳ میٹر فی مربع سیکنڈ سے اسراع کرتی ۲ کلوگرام گاڑی پر محصلہ قوت معلوم کریں۔",
                "options": ["-۶ نیوٹن", "۶ نیوٹن", "-۵ نیوٹن", "۵ نیوٹن"],
                "answer": "-۶ نیوٹن",
            },
        },
        "evidence": _make_evidence(),
    }
    record.update(overrides)
    return record


def test_paired_translations_in_one_record_treated_as_single_clean_record() -> None:
    record = _make_paired_mcq()
    flags = rev.review_record(record, editions=SYNTHETIC_CATALOG)
    batch = rev.review_records([record], editions=SYNTHETIC_CATALOG)

    assert flags == []
    assert batch == {"SYN-PHY-001": []}


def test_separate_records_translating_same_objective_and_parameters_flagged() -> None:
    rec_en = {
        "id": "SYN-DUP-EN",
        "subject": "Physics",
        "objective": "compute_net_force_from_mass_and_acceleration",
        "kind": "short",
        "prompt": "Calculate the net force on a 4 kg block at 5 m/s^2.",
        "evidence": _make_evidence(),
    }
    rec_ur = {
        "id": "SYN-DUP-UR",
        "subject": "Physics",
        "objective": "compute_net_force_from_mass_and_acceleration",
        "kind": "short",
        "prompt": "۴ کلوگرام بلاک پر ۵ میٹر فی مربع سیکنڈ اسراع کے لیے محصلہ قوت معلوم کریں۔",
        "evidence": _make_evidence(),
    }

    result = rev.review_records([rec_en, rec_ur], editions=SYNTHETIC_CATALOG)
    assert rev.FLAG_NEAR_DUPLICATE in result["SYN-DUP-EN"]
    assert rev.FLAG_NEAR_DUPLICATE in result["SYN-DUP-UR"]


def test_urdu_diacritics_and_joiners_queued_and_original_spelling_preserved() -> None:
    with_marks = "قُوَّت اور خوش\u200cخطی کـی تعریف لکھیں۔"
    plain_urdu = "قوت اور خوشخطی کی تعریف لکھیں۔"
    rec_a = {
        "id": "SYN-UR-A",
        "subject": "Physics",
        "kind": "short",
        "prompt": with_marks,
        "evidence": _make_evidence(),
    }
    rec_b = {
        "id": "SYN-UR-B",
        "subject": "Physics",
        "kind": "short",
        "prompt": plain_urdu,
        "evidence": _make_evidence(),
    }
    snapshot_a = deepcopy(rec_a)
    snapshot_b = deepcopy(rec_b)

    result = rev.review_records([rec_a, rec_b], editions=SYNTHETIC_CATALOG)

    assert rev.FLAG_URDU_VARIANT in result["SYN-UR-A"]
    assert rev.FLAG_NEAR_DUPLICATE in result["SYN-UR-A"]
    assert rev.FLAG_URDU_VARIANT in result["SYN-UR-B"]
    assert rev.FLAG_NEAR_DUPLICATE in result["SYN-UR-B"]
    # Original spelling (harakat, ZWNJ, tatweel) must never be mutated.
    assert rec_a == snapshot_a
    assert rec_b == snapshot_b
    # Distinct base letters (Alef Madda vs Alef) must remain distinct.
    assert rev.normalize_text("آم") != rev.normalize_text("ام")


def test_translation_adding_claim_absent_from_cited_edition_is_held() -> None:
    extra_sentence_rec = _make_paired_mcq(
        id="SYN-CLAIM-1",
        translations={
            "en": {
                "prompt": "Define displacement as the shortest directed distance between two points.",
            },
            "ur": {
                "prompt": (
                    "دو نقاط کے درمیان کم از کم سمتی فاصلے کو ہٹاؤ کہتے ہیں۔ "
                    "یہ ہمیشہ طے کردہ فاصلے سے زیادہ ہوتا ہے۔"
                ),
            },
        },
        kind="short",
        evidence=_make_evidence(
            scope="Unit 2: Kinematics",
            passage="Displacement is the shortest directed distance between two points.",
        ),
        scope="Unit 2: Kinematics",
    )
    extra_qualifier_rec = _make_paired_mcq(
        id="SYN-CLAIM-2",
        translations={
            "en": {
                "prompt": "State the relation between force and acceleration.",
            },
            "ur": {
                "prompt": "صرف خلا میں قوت اور اسراع کے درمیان تعلق بیان کریں۔",
            },
        },
        kind="short",
    )

    assert rev.FLAG_TRANSLATION_CLAIM in rev.review_record(
        extra_sentence_rec, editions=SYNTHETIC_CATALOG
    )
    assert rev.FLAG_TRANSLATION_CLAIM in rev.review_record(
        extra_qualifier_rec, editions=SYNTHETIC_CATALOG
    )


def test_page_outside_edition_or_excluded_syllabus_flagged_for_scope_correction() -> None:
    out_of_range = _make_paired_mcq(
        id="SYN-PAGE-OUT",
        evidence=_make_evidence(printed_page=215, pdf_page=220),
    )
    non_positive_page = _make_paired_mcq(
        id="SYN-PAGE-ZERO",
        evidence=_make_evidence(printed_page=0),
    )
    excluded_scope = _make_paired_mcq(
        id="SYN-EXCL-SCOPE",
        scope="Appendix X: Historical Notes",
        evidence=_make_evidence(scope="Appendix X: Historical Notes"),
    )
    excluded_page = _make_paired_mcq(
        id="SYN-EXCL-PAGE",
        evidence=_make_evidence(printed_page=180),
    )
    mismatched_subject = _make_paired_mcq(
        id="SYN-SUBJ-MIS",
        subject="Chemistry",
    )

    for rec in (
        out_of_range,
        non_positive_page,
        excluded_scope,
        excluded_page,
        mismatched_subject,
    ):
        assert rev.FLAG_SCOPE_MISMATCH in rev.review_record(
            rec, editions=SYNTHETIC_CATALOG
        )


def test_two_distinct_objectives_citing_same_passage_are_both_kept() -> None:
    shared_evidence = _make_evidence(
        scope="Unit 2: Kinematics",
        printed_page=19,
        pdf_page=25,
        passage=(
            "Acceleration is the rate of change of velocity with time. "
            "Its SI unit is m/s^2."
        ),
    )
    rec_def = {
        "id": "SYN-OBJ-1",
        "subject": "Physics",
        "objective": "define_acceleration",
        "kind": "short",
        "scope": "Unit 2: Kinematics",
        "prompt": "Define acceleration in terms of velocity and time.",
        "evidence": shared_evidence,
    }
    rec_unit = {
        "id": "SYN-OBJ-2",
        "subject": "Physics",
        "objective": "identify_si_unit_of_acceleration",
        "kind": "mcq",
        "scope": "Unit 2: Kinematics",
        "prompt": "What is the SI unit of acceleration?",
        "options": ["m/s", "m/s^2", "N", "J"],
        "answer": "m/s^2",
        "evidence": shared_evidence,
    }

    result = rev.review_records([rec_def, rec_unit], editions=SYNTHETIC_CATALOG)
    assert result == {"SYN-OBJ-1": [], "SYN-OBJ-2": []}


def test_signs_and_exponents_preserved_in_normalization_and_comparisons() -> None:
    assert rev.normalize_text("-5 m/s^2") != rev.normalize_text("5 m/s^2")
    assert rev.normalize_text("10^-3") == rev.normalize_text("10⁻³")
    assert rev.normalize_text("10^-3") != rev.normalize_text("10^3")
    assert rev.normalize_text("x^2 - 4x + 4") != rev.normalize_text("x^2 + 4x + 4")
    assert rev.normalize_text("x^2 - 4x + 4") != rev.normalize_text("x^3 - 4x + 4")
    assert rev.normalize_text("(-3)^2") != rev.normalize_text("-3^2")

    math_editions = {
        "Synthetic Maths Grade 9 (2026 Trial)": {
            "subject": "Mathematics",
            "printed_pages": (1, 200),
            "pdf_pages": (1, 208),
            "allowed_scopes": ["Unit 1: Exponents"],
        }
    }
    math_ev = {
        "subject": "Mathematics",
        "edition": "Synthetic Maths Grade 9 (2026 Trial)",
        "printed_page": 14,
        "pdf_page": 20,
        "scope": "Unit 1: Exponents",
        "passage": "For non-zero base b and integer n, b^-n = 1 / b^n.",
    }
    neg_exp = {
        "id": "SYN-EXP-NEG",
        "subject": "Mathematics",
        "objective": "evaluate_integer_power",
        "kind": "short",
        "prompt": "Evaluate the expression 2^-3.",
        "evidence": math_ev,
    }
    pos_exp = {
        "id": "SYN-EXP-POS",
        "subject": "Mathematics",
        "objective": "evaluate_integer_power",
        "kind": "short",
        "prompt": "Evaluate the expression 2^3.",
        "evidence": math_ev,
    }
    pair_result = rev.review_records([neg_exp, pos_exp], editions=math_editions)
    assert pair_result == {"SYN-EXP-NEG": [], "SYN-EXP-POS": []}

    dropped_sign_translation = _make_paired_mcq(
        id="SYN-SIGN-DROP",
        translations={
            "en": {
                "prompt": "Find the force on a 2 kg cart accelerating at -3 m/s^2.",
                "options": ["-6 N", "6 N", "-5 N", "5 N"],
                "answer": "-6 N",
            },
            "ur": {
                "prompt": "۳ میٹر فی مربع سیکنڈ سے اسراع کرتی ۲ کلوگرام گاڑی پر قوت معلوم کریں۔",
                "options": ["-۶ نیوٹن", "۶ نیوٹن", "-۵ نیوٹن", "۵ نیوٹن"],
                "answer": "۶ نیوٹن",
            },
        },
    )
    dropped_flags = rev.review_record(
        dropped_sign_translation, editions=SYNTHETIC_CATALOG
    )
    assert rev.FLAG_TRANSLATION_CLAIM in dropped_flags
    assert rev.FLAG_INVALID_MCQ in dropped_flags


def test_missing_evidence_flagged_and_never_counts_as_verified() -> None:
    no_evidence = {
        "id": "SYN-MISS-1",
        "subject": "Physics",
        "kind": "short",
        "prompt": "State Newton's first law.",
        "reviewer_decision": "verified",
    }
    missing_pdf_page = _make_paired_mcq(
        id="SYN-MISS-2",
        reviewer_decision="verified",
        evidence={
            "subject": "Physics",
            "edition": SYNTHETIC_EDITION,
            "printed_page": 42,
            "scope": "Unit 3: Dynamics",
            "passage": "F = m * a",
        },
    )
    missing_id = _make_paired_mcq(id="")

    res = rev.review_records(
        [no_evidence, missing_pdf_page, missing_id],
        editions=SYNTHETIC_CATALOG,
    )
    assert rev.FLAG_MISSING_EVIDENCE in res["SYN-MISS-1"]
    assert rev.FLAG_MISSING_EVIDENCE in res["SYN-MISS-2"]
    assert rev.FLAG_MISSING_EVIDENCE in res["<missing-id-2>"]
    for flag_list in res.values():
        assert "verified" not in flag_list


def test_invalid_mcq_answers_detected() -> None:
    wrong_key = _make_paired_mcq(
        id="SYN-MCQ-1",
        translations={
            "en": {
                "prompt": "Find the net force on a 2 kg cart at 3 m/s^2.",
                "options": ["2 N", "5 N", "6 N", "9 N"],
                "answer": "12 N",
            }
        },
    )
    duplicate_sign_opts = _make_paired_mcq(
        id="SYN-MCQ-2",
        translations={
            "en": {
                "prompt": "Select the negative acceleration value.",
                "options": ["-5 m/s^2", "−5 m/s^2", "5 m/s^2", "0 m/s^2"],
                "answer": "-5 m/s^2",
            }
        },
    )
    misaligned_bilingual_idx = _make_paired_mcq(
        id="SYN-MCQ-3",
        translations={
            "en": {
                "prompt": "Find the net force on a 2 kg cart at 3 m/s^2.",
                "options": ["5 N", "6 N", "1 N", "9 N"],
                "answer": "6 N",
            },
            "ur": {
                "prompt": "۲ کلوگرام گاڑی پر ۳ میٹر فی مربع سیکنڈ اسراع کے لیے قوت معلوم کریں۔",
                "options": ["۶ نیوٹن", "۵ نیوٹن", "۱ نیوٹن", "۹ نیوٹن"],
                "answer": "۶ نیوٹن",
            },
        },
    )

    for rec in (wrong_key, duplicate_sign_opts, misaligned_bilingual_idx):
        assert rev.FLAG_INVALID_MCQ in rev.review_record(
            rec, editions=SYNTHETIC_CATALOG
        )


def test_unit_mismatches_detected_across_prompt_answer_translations_and_evidence() -> None:
    target_unit_mismatch = {
        "id": "SYN-UNIT-1",
        "subject": "Physics",
        "kind": "mcq",
        "scope": "Unit 2: Kinematics",
        "prompt": "A cyclist covers 100 m in 10 s. What is the speed in m/s?",
        "options": ["10 km/h", "20 km/h", "5 km/h", "15 km/h"],
        "answer": "10 km/h",
        "evidence": _make_evidence(
            scope="Unit 2: Kinematics",
            passage="Average speed v = d / t, expressed in m/s.",
        ),
    }
    translation_unit_mismatch = _make_paired_mcq(
        id="SYN-UNIT-2",
        translations={
            "en": {
                "prompt": "Find the net force on a 2 kg cart accelerating at -3 m/s^2.",
                "options": ["-6 N", "6 N", "-5 N", "5 N"],
                "answer": "-6 N",
            },
            "ur": {
                "prompt": "-۳ میٹر فی سیکنڈ سے حرکت کرتی ۲ کلوگرام گاڑی پر قوت معلوم کریں۔",
                "options": ["-۶ نیوٹن", "۶ نیوٹن", "-۵ نیوٹن", "۵ نیوٹن"],
                "answer": "-۶ نیوٹن",
            },
        },
    )
    evidence_constant_unit_mismatch = {
        "id": "SYN-UNIT-3",
        "subject": "Physics",
        "kind": "mcq",
        "scope": "Unit 2: Kinematics",
        "prompt": "What is the magnitude of gravitational acceleration near Earth's surface?",
        "options": ["9.8 m/s", "9.8 km/h", "9.8 N", "9.8 J"],
        "answer": "9.8 m/s",
        "evidence": _make_evidence(
            scope="Unit 2: Kinematics",
            passage="Near Earth's surface, gravitational acceleration g is 9.8 m/s^2.",
        ),
    }

    for rec in (
        target_unit_mismatch,
        translation_unit_mismatch,
        evidence_constant_unit_mismatch,
    ):
        assert rev.FLAG_UNIT_MISMATCH in rev.review_record(
            rec, editions=SYNTHETIC_CATALOG
        )


def test_generated_keys_preserve_real_ids_and_all_rows() -> None:
    ids = ["A", "A", "A#1", "", "<missing-id-3>"]
    result = rev.review_records([_make_paired_mcq(id=i) for i in ids])
    assert len(result) == len(ids)
    assert {"A", "A#1", "<missing-id-3>"} <= result.keys()

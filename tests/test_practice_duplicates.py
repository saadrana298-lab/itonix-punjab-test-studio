import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.practice_duplicates import audit


def _row(rid, subject, en_q, en_opts=None, ur_q="", ur_opts=None):
    en = {"question": en_q, **({"options": en_opts} if en_opts is not None else {})}
    ur = {"question": ur_q, **({"options": ur_opts} if ur_opts is not None else {})}
    return {"id": rid, "subject": subject, "en": en, "urdu": ur}


def test_nfc_whitespace_and_either_language_order():
    rows = [
        _row("q3", "Physics", "Caf\u00e9  unit?", [" J ", "W"], "توانائی؟", ["جول"]),
        _row("q1", "Physics", "Unique EN", ["A", "B"], "  \u0622\u0628  کیا؟ ", ["مائع"]),
        _row("q2", "Physics", "Cafe\u0301\n\tunit?", ["J", "  W"], "مختلف", ["جول"]),
        _row("q4", "Physics", "Other EN", ["C", "D"], "\u0627\u0653\u0628\tکیا؟", [" مائع "]),
        _row("q5", "Physics", "Caf\u00e9 unit?", ["J", "W"], "توانائی؟", ["جول"]),
    ]
    assert audit(rows) == ["q3", "q1", "q2", "q4", "q5"]


def test_subject_options_and_optional_fields():
    rows = [
        _row("a1", "Math", "Define set."),
        _row("a2", "Bio", "Define set."),
        _row("a3", "Math", "Define set.", ["x", "y"]),
        _row("a4", "Math", "  Define   set. ", []),
        _row("a5", "Math", "First unique", ["1", "2"]),
        _row("a6", "Math", "Second unique", ["1", "3"]),
    ]
    assert audit((r for r in rows)) == ["a1", "a4"]

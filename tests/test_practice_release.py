from pathlib import PurePath
import sys

sys.path.insert(0, str(PurePath(__file__).parents[1]))
from scripts.practice_release import holds  # noqa: E402

SHA = "0123456789abcdef" * 4


def _doc(**over):
    return {"sha256": SHA, "pdf": 2, "pages": 5} | over


def _row(rid="r1", **over):
    return {"id": rid, "reviewed": True, "current": True, "in_scope": True, "en": _doc(), "urdu": _doc()} | over


def test_valid_and_id_constraints():
    assert holds(r for r in [_row("a"), _row("b", en=_doc(pdf=5, pages=5))]) == []
    assert holds([_row("dup"), _row("dup"), _row("ok")]) == ["dup"]
    assert len(holds([_row(""), _row("  "), _row(None), _row(7), _row(True), {}])) == 6


def test_evidence_and_type_constraints():
    cases = [
        _row("f1", reviewed=False), _row("f2", current=1), _row("f3", in_scope="True"),
        _row("e1", en="bad"), _row("e2", urdu=_doc(sha256=SHA.upper())), _row("m1", urdu={}),
        _row("e3", en=_doc(sha256="a" * 63)), _row("e4", urdu=_doc(sha256="g" * 64)),
        _row("p1", en=_doc(pdf=0)), _row("p2", urdu=_doc(pages=-1)), _row("p3", en=_doc(pdf=6, pages=5)),
        _row("p4", en=_doc(pdf=2.0)), _row("b1", en=_doc(pdf=True, pages=2)), _row("b2", urdu=_doc(pdf=1, pages=True)),
    ]
    assert holds([_row("ok"), *cases]) == [c["id"] for c in cases]

from scripts.practice_checks import check


def _row(rid="1", kind="short", en_opts=None, ur_opts=None, en_a="A", ur_a="الف"):
    en = {"question": "Q?", "answer": en_a}
    ur = {"question": "سوال؟", "answer": ur_a}
    if en_opts is not None:
        en["options"] = en_opts
    if ur_opts is not None:
        ur["options"] = ur_opts
    return {"id": rid, "kind": kind, "en": en, "urdu": ur}


def test_valid_and_duplicate_id():
    assert check([_row("1"), _row("2")]) == []
    res = check([_row("1"), _row("1")])
    assert res == [("1", "duplicate id")]


def test_missing_question_or_answer():
    r = _row("1")
    r["en"]["question"] = "   "
    r["urdu"]["answer"] = ""
    res = check([r])
    assert ("1", "missing en question") in res
    assert ("1", "missing urdu answer") in res


def test_mcq_options_answer_and_key_index():
    ok = _row("1", "mcq", ["A", "B", "C", "D"], ["الف", "ب", "ج", "د"], "B", "ب")
    assert check([ok]) == []

    dup_opt = _row("2", "mcq", ["A", " A ", "C", "D"], ["الف", "ب", "ج", "د"], "A", "الف")
    assert ("2", "en mcq options") in check([dup_opt])

    bad_ans = _row("3", "mcq", ["A", "B", "C", "D"], ["الف", "ب", "ج", "د"], "Z", "الف")
    assert ("3", "en mcq answer not in options") in check([bad_ans])

    mismatch = _row("4", "mcq", ["A", "B", "C", "D"], ["الف", "ب", "ج", "د"], "A", "ب")
    assert check([mismatch]) == [("4", "mcq key index mismatch")]

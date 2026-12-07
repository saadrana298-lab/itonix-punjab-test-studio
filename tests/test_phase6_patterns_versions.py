"""Phase 6 tests: pattern validation, attempt-any marks, chapter allocations, A/B/C versions & answer keys."""

from flask.testing import FlaskClient
import pymupdf

from test_security import register


def test_pattern_validation_attempt_any_marks_and_unequal_guard(app):
    raw = FlaskClient(app)
    csrf = register(raw, "pat@example.test")

    # Attempt count > print count MUST be rejected.
    bad_attempt = raw.post("/api/v1/patterns", json={
        "name": "Invalid Attempt", "level": "9", "subject": "Physics",
        "sections": [{"kind": "short", "print_count": 5, "attempt_count": 6, "marks_each": 2}],
    }, headers={"X-CSRF-Token": csrf})
    assert bad_attempt.status_code == 400

    # Optional questions with unequal marks without explicit marking_rule MUST be rejected.
    bad_unequal = raw.post("/api/v1/patterns", json={
        "name": "Ambiguous Optional", "level": "9", "subject": "Physics",
        "sections": [{
            "kind": "long", "print_count": 3, "attempt_count": 2, "marks_each": 5,
            "item_marks": [5, 8, 5],
        }],
    }, headers={"X-CSRF-Token": csrf})
    assert bad_unequal.status_code == 400

    # Chapter allocations summing > print_count MUST be rejected.
    bad_alloc = raw.post("/api/v1/patterns", json={
        "name": "Over-allocated", "level": "9", "subject": "Physics",
        "sections": [{
            "kind": "short", "print_count": 2, "attempt_count": 2, "marks_each": 2,
            "chapter_allocations": {"Kinematics": 2, "Dynamics": 1},
        }],
    }, headers={"X-CSRF-Token": csrf})
    assert bad_alloc.status_code == 400

    # Valid pattern: 12 MCQs (12x1=12) + Attempt 5 of 8 shorts (5x2=10) + Attempt 2 of 3 longs (2x9=18) => 40 marks!
    ok = raw.post("/api/v1/patterns", json={
        "name": "Physics Standard 40", "level": "9", "subject": "Physics", "exam_year": "2026",
        "sections": [
            {"kind": "mcq", "print_count": 12, "attempt_count": 12, "marks_each": 1},
            {"kind": "short", "print_count": 8, "attempt_count": 5, "marks_each": 2},
            {"kind": "long", "print_count": 3, "attempt_count": 2, "marks_each": 9},
        ],
    }, headers={"X-CSRF-Token": csrf})
    assert ok.status_code == 201
    pat = ok.get_json()["pattern"]
    assert pat["total_marks"] == 40  # calculated strictly from required attempts (12 + 10 + 18)

    # Generate from saved pattern -> preview, text, and PDF all match 40 marks and Attempt any 5 of 8!
    gen = raw.post("/api/v1/papers", json={"pattern_id": pat["id"]}, headers={"X-CSRF-Token": csrf})
    assert gen.status_code == 200
    body = gen.get_json()
    assert body["paper"]["marks"] == 40
    assert len(body["paper"]["shorts"]) == 8
    assert len(body["paper"]["longs"]) == 3
    assert "Attempt any 5 of 8" in body["paper_text"]
    pdf_bytes = raw.get(f"/paper/{body['public_id']}/paper.pdf").data
    pdf_text = "\n".join(p.get_text() for p in pymupdf.open(stream=pdf_bytes, filetype="pdf"))
    assert "Total marks: 40" in pdf_text
    assert "Attempt any 5 out of 8" in pdf_text


def test_multi_version_abc_answer_keys_and_atomic_credit_charging(app):
    raw = FlaskClient(app)
    csrf = register(raw, "ver@example.test")

    # Generate 3 versions (A, B, C) -> reserves and consumes exactly 3 free credits.
    res = raw.post("/api/v1/papers", json={
        "level": "10", "subject": "Physics",
        "mcq_count": 6, "short_count": 4, "attempt_short": 3, "long_count": 2, "attempt_long": 1,
        "mcq_marks": 1, "short_marks": 2, "long_marks": 5,
        "version_count": 3,
    }, headers={"X-CSRF-Token": csrf, "Idempotency-Key": "abc-set-1"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["version_count"] == 3
    assert len(data["versions"]) == 3
    assert [v["version_label"] for v in data["versions"]] == ["A", "B", "C"]

    # Every version has equivalent total marks (6 + 3*2 + 1*5 = 17) and aligned MCQ answer keys!
    for v in data["versions"]:
        assert v["paper"]["marks"] == 17
        assert f"VERSION {v['version_label']}" in v["paper_text"]
        assert f"ANSWER KEY [VERSION {v['version_label']}]" in v["answer_key"]
        for idx, mcq in enumerate(v["paper"]["mcqs"], 1):
            assert mcq["answer"] in mcq["options"]
            letter = "ABCD"[mcq["options"].index(mcq["answer"])]
            assert f"{idx}. {mcq['text']}  ->  ({letter}) {mcq['answer']}" in v["answer_key"]

    # Exactly 3 credits used (12 remaining).
    assert raw.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 3

    # Consume 11 more single papers -> 14 used (only 1 remaining).
    for i in range(11):
        assert raw.post("/api/v1/papers", json={
            "level": "9", "subject": "Physics", "mcq_count": 1, "short_count": 0, "long_count": 0
        }, headers={"X-CSRF-Token": csrf, "Idempotency-Key": f"single-{i}"}).status_code == 200
    assert raw.get("/api/v1/me").get_json()["entitlement"]["free_remaining"] == 1

    # Trying to generate 3 versions when only 1 credit remains is rejected atomically (402) with 0 partial charge!
    over = raw.post("/api/v1/papers", json={
        "level": "9", "subject": "Physics", "mcq_count": 2, "short_count": 0, "long_count": 0,
        "version_count": 3,
    }, headers={"X-CSRF-Token": csrf, "Idempotency-Key": "over-3"})
    assert over.status_code == 402
    assert raw.get("/api/v1/me").get_json()["entitlement"]["free_remaining"] == 1


def test_reviewed_chapter_allocation_and_alternate_versions_shortage_releases_credits(client, app):
    teacher = FlaskClient(app)
    c_t = register(teacher, "alt-ver@example.test")

    # Add 4 reviewed MCQs in Kinematics and 2 in Dynamics.
    for i in range(4):
        q = client.post("/api/v1/admin/reviewed-questions", json={
            "level": "9", "subject": "Physics", "chapter": "Kinematics", "kind": "mcq",
            "prompt_text": f"Kinematics MCQ {i}?", "options": ["A", "B", "C", "D"], "correct_answer": "A",
        }).get_json()["question"]
        client.post(f"/api/v1/admin/reviewed-questions/{q['id']}/review", json={"decision": "reviewed"})
    for i in range(2):
        q = client.post("/api/v1/admin/reviewed-questions", json={
            "level": "9", "subject": "Physics", "chapter": "Dynamics", "kind": "mcq",
            "prompt_text": f"Dynamics MCQ {i}?", "options": ["A", "B", "C", "D"], "correct_answer": "B",
        }).get_json()["question"]
        client.post(f"/api/v1/admin/reviewed-questions/{q['id']}/review", json={"decision": "reviewed"})

    # 2 versions with alternate questions: 2 Kinematics + 1 Dynamics per version (needs 4 Kin + 2 Dyn -> exact fit!).
    ok = teacher.post("/api/v1/papers", json={
        "level": "9", "subject": "Physics", "chapters": ["Kinematics", "Dynamics"],
        "generation_mode": "reviewed_only", "version_count": 2, "use_alternate_questions": True,
        "sections": [{
            "kind": "mcq", "print_count": 3, "attempt_count": 3, "marks_each": 1,
            "chapter_allocations": {"Kinematics": 2, "Dynamics": 1},
        }],
    }, headers={"X-CSRF-Token": c_t})
    assert ok.status_code == 200
    v_a = {q["text"] for q in ok.get_json()["versions"][0]["paper"]["mcqs"]}
    v_b = {q["text"] for q in ok.get_json()["versions"][1]["paper"]["mcqs"]}
    assert v_a.isdisjoint(v_b)  # zero overlap between alternate versions!
    assert teacher.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 2

    # 3 alternate versions need 6 Kinematics -> fails with 422 and releases ALL 3 reserved credits!
    short = teacher.post("/api/v1/papers", json={
        "level": "9", "subject": "Physics", "chapters": ["Kinematics", "Dynamics"],
        "generation_mode": "reviewed_only", "version_count": 3, "use_alternate_questions": True,
        "sections": [{
            "kind": "mcq", "print_count": 3, "attempt_count": 3, "marks_each": 1,
            "chapter_allocations": {"Kinematics": 2, "Dynamics": 1},
        }],
    }, headers={"X-CSRF-Token": c_t})
    assert short.status_code == 422
    assert teacher.get("/api/v1/me").get_json()["entitlement"]["free_used"] == 2

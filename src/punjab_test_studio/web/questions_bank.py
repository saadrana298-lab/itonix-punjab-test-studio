"""Structured textbook-based question bank, reviewer workflow, and strict reviewed-only filtering."""

import json
import secrets
from flask import current_app

from ..core.catalog import boards_for, chapters_of, level_label, subjects_of
from ..core.constants import LEVEL_ORDER
from ..core.helpers import shuffled

from .audit import record_audit_event
from .database import db
from .institutes import get_active_membership
from .permissions import (
    CONTENT_ADMIN_ROLES,
    INSTITUTE_ROLE_COORDINATOR,
    INSTITUTE_ROLE_OWNER,
    has_platform_role,
)
from .time_utils import format_display_time, utc_now

REVIEW_STATUSES = ("draft", "reviewed", "rejected")
DIFFICULTIES = ("", "easy", "medium", "hard")
GENERATION_MODES = ("legacy_practice", "reviewed_only")


class ReviewedShortageError(ValueError):
    """Raised when reviewed_only mode lacks enough reviewed questions for the exact filters."""

    def __init__(self, message: str, shortages: dict):
        super().__init__(message)
        self.shortages = shortages


def _hydrate_question(row) -> dict:
    item = dict(row)
    try:
        item["options"] = json.loads(item.get("options_json") or "[]")
    except ValueError:
        item["options"] = []
    item["created_display"] = format_display_time(item.get("created_at"))
    item["reviewed_display"] = format_display_time(item.get("reviewed_at"))
    return item


def create_structured_question(payload: dict, *, actor, scope: str = "platform", institute_id: int | None = None) -> dict:
    """Create a structured question in ``draft`` status (never auto-verified)."""
    if scope not in ("platform", "institute"):
        raise ValueError("scope must be 'platform' or 'institute'.")
    if scope == "platform":
        if not has_platform_role(actor, CONTENT_ADMIN_ROLES):
            raise PermissionError("Content reviewer or admin role required for platform questions.")
        institute_id = None
    else:
        if not institute_id:
            raise ValueError("institute_id is required for institute questions.")
        m = get_active_membership(actor["id"], int(institute_id))
        if m is None or m["role"] not in (INSTITUTE_ROLE_OWNER, INSTITUTE_ROLE_COORDINATOR):
            raise PermissionError("Institute owner or coordinator role required.")
        institute_id = int(institute_id)

    level = str(payload.get("level") or "").strip()
    subject = str(payload.get("subject") or "").strip()
    if level not in LEVEL_ORDER or subject not in subjects_of(level):
        raise ValueError("Select a valid class/level and subject.")

    chapter = str(payload.get("chapter") or "").strip()
    valid_chapters = chapters_of(level, subject)
    if chapter and valid_chapters and chapter not in valid_chapters:
        raise ValueError("Chapter must match the selected subject syllabus.")

    kind = str(payload.get("kind") or "").strip().lower()
    if kind not in ("mcq", "short", "long"):
        raise ValueError("Question kind must be mcq, short, or long.")

    prompt_text = str(payload.get("prompt_text") or payload.get("question") or "").strip()
    if not 3 <= len(prompt_text) <= 4000:
        raise ValueError("Question wording must be between 3 and 4000 characters.")

    medium = str(payload.get("medium") or "English Medium").strip()[:64]
    board = str(payload.get("board") or "").strip()[:120]
    edition = str(payload.get("textbook_edition") or payload.get("edition") or "").strip()[:120]
    source_page = str(payload.get("source_page_ref") or payload.get("source_page") or "").strip()[:80]
    difficulty = str(payload.get("difficulty") or "").strip().lower()
    if difficulty not in DIFFICULTIES:
        raise ValueError("Difficulty must be easy, medium, hard, or blank.")

    raw_marks = payload.get("default_marks", 1 if kind == "mcq" else (2 if kind == "short" else 5))
    try:
        default_marks = int(raw_marks)
    except (TypeError, ValueError) as exc:
        raise ValueError("default_marks must be a whole number.") from exc
    if not 1 <= default_marks <= 100:
        raise ValueError("default_marks must be between 1 and 100.")

    source_book_id = payload.get("source_book_id")
    if source_book_id in ("", None, 0, "0"):
        source_book_id = None
    else:
        source_book_id = int(source_book_id)
        if db().execute("SELECT 1 FROM library_books WHERE id=?", (source_book_id,)).fetchone() is None:
            raise ValueError("Referenced source book does not exist.")

    options = []
    correct_answer = ""
    if kind == "mcq":
        raw_opts = payload.get("options") or []
        if not isinstance(raw_opts, list) or len(raw_opts) != 4:
            raise ValueError("An MCQ requires exactly 4 options.")
        options = [str(o).strip() for o in raw_opts]
        if any(not o or len(o) > 1000 for o in options):
            raise ValueError("All 4 MCQ options must be non-empty.")
        correct_answer = str(payload.get("correct_answer") or payload.get("answer") or "").strip()
        if correct_answer not in options:
            raise ValueError("Correct answer must exactly match one of the 4 MCQ options.")

    now_dt = utc_now()
    with db().transaction():
        row = db().execute(
            "INSERT INTO questions("
            "scope, institute_id, level, subject, chapter, medium, board, textbook_edition, "
            "source_book_id, source_page_ref, kind, prompt_text, options_json, correct_answer, "
            "default_marks, difficulty, review_status, is_legacy_import, created_by_user_id, created_at, updated_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', 0, ?, ?, ?) RETURNING id",
            (
                scope, institute_id, level, subject, chapter, medium, board, edition,
                source_book_id, source_page, kind, prompt_text, json.dumps(options, ensure_ascii=False),
                correct_answer, default_marks, difficulty, actor["id"], db().ts(now_dt), db().ts(now_dt),
            ),
        ).fetchone()
        qid = row["id"]
        record_audit_event(
            action="question.created",
            target_type="question",
            target_id=qid,
            actor_user_id=actor["id"],
            institute_id=institute_id,
            metadata={"level": level, "subject": subject, "chapter": chapter, "kind": kind, "review_status": "draft"},
            connection=db(),
        )
        created = db().execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
    return _hydrate_question(created)


def review_structured_question(question_id: int, *, reviewer, decision: str, note: str = "") -> dict:
    """Mark a structured question reviewed or rejected (authorized reviewers only)."""
    if decision not in ("reviewed", "rejected", "draft"):
        raise ValueError("Decision must be reviewed, rejected, or draft.")
    now_dt = utc_now()
    with db().transaction():
        q = db().execute("SELECT * FROM questions WHERE id=?", (question_id,)).fetchone()
        if q is None:
            raise KeyError(question_id)
        if q["scope"] == "platform":
            if not has_platform_role(reviewer, CONTENT_ADMIN_ROLES):
                raise PermissionError("Only authorized content reviewers may review platform questions.")
        else:
            is_plat = has_platform_role(reviewer, CONTENT_ADMIN_ROLES)
            m = get_active_membership(reviewer["id"], q["institute_id"]) if q["institute_id"] else None
            if not is_plat and (m is None or m["role"] not in (INSTITUTE_ROLE_OWNER, INSTITUTE_ROLE_COORDINATOR)):
                raise PermissionError("Only institute owners/coordinators or platform reviewers may review institute questions.")

        db().execute(
            "UPDATE questions SET review_status=?, reviewed_by_user_id=?, reviewed_at=?, "
            "review_note=?, updated_at=? WHERE id=?",
            (decision, reviewer["id"], db().ts(now_dt), str(note or "").strip()[:500], db().ts(now_dt), question_id),
        )
        record_audit_event(
            action=f"question.review_{decision}",
            target_type="question",
            target_id=question_id,
            actor_user_id=reviewer["id"],
            institute_id=q["institute_id"],
            reason=str(note or "").strip()[:300],
            metadata={"previous_status": q["review_status"], "new_status": decision},
            connection=db(),
        )
        updated = db().execute("SELECT * FROM questions WHERE id=?", (question_id,)).fetchone()
    return _hydrate_question(updated)


def list_structured_questions(
    *,
    level: str = "",
    subject: str = "",
    chapter: str = "",
    medium: str = "",
    edition: str = "",
    review_status: str = "",
    institute_id: int | None = None,
    include_platform: bool = True,
    limit: int = 200,
) -> list[dict]:
    bounded = max(1, min(int(limit), 500))
    l_f = str(level or "").strip()
    s_f = str(subject or "").strip()
    c_f = str(chapter or "").strip()
    m_f = str(medium or "").strip()
    e_f = str(edition or "").strip()
    r_f = str(review_status or "").strip()

    if institute_id is not None and include_platform:
        query = (
            "SELECT q.*, b.title AS source_book_title, u.email AS reviewer_email "
            "FROM questions q "
            "LEFT JOIN library_books b ON b.id = q.source_book_id "
            "LEFT JOIN users u ON u.id = q.reviewed_by_user_id "
            "WHERE ((q.scope='platform' AND q.institute_id IS NULL) OR (q.scope='institute' AND q.institute_id=?)) "
            "AND (? = '' OR q.level = ?) "
            "AND (? = '' OR q.subject = ?) "
            "AND (? = '' OR q.chapter = ?) "
            "AND (? = '' OR q.medium = ?) "
            "AND (? = '' OR q.textbook_edition = ?) "
            "AND (? = '' OR q.review_status = ?) "
            "ORDER BY q.id DESC LIMIT ?"
        )
        params = (int(institute_id), l_f, l_f, s_f, s_f, c_f, c_f, m_f, m_f, e_f, e_f, r_f, r_f, bounded)
    elif institute_id is not None:
        query = (
            "SELECT q.*, b.title AS source_book_title, u.email AS reviewer_email "
            "FROM questions q "
            "LEFT JOIN library_books b ON b.id = q.source_book_id "
            "LEFT JOIN users u ON u.id = q.reviewed_by_user_id "
            "WHERE q.scope='institute' AND q.institute_id=? "
            "AND (? = '' OR q.level = ?) "
            "AND (? = '' OR q.subject = ?) "
            "AND (? = '' OR q.chapter = ?) "
            "AND (? = '' OR q.medium = ?) "
            "AND (? = '' OR q.textbook_edition = ?) "
            "AND (? = '' OR q.review_status = ?) "
            "ORDER BY q.id DESC LIMIT ?"
        )
        params = (int(institute_id), l_f, l_f, s_f, s_f, c_f, c_f, m_f, m_f, e_f, e_f, r_f, r_f, bounded)
    else:
        query = (
            "SELECT q.*, b.title AS source_book_title, u.email AS reviewer_email "
            "FROM questions q "
            "LEFT JOIN library_books b ON b.id = q.source_book_id "
            "LEFT JOIN users u ON u.id = q.reviewed_by_user_id "
            "WHERE q.scope='platform' AND q.institute_id IS NULL "
            "AND (? = '' OR q.level = ?) "
            "AND (? = '' OR q.subject = ?) "
            "AND (? = '' OR q.chapter = ?) "
            "AND (? = '' OR q.medium = ?) "
            "AND (? = '' OR q.textbook_edition = ?) "
            "AND (? = '' OR q.review_status = ?) "
            "ORDER BY q.id DESC LIMIT ?"
        )
        params = (l_f, l_f, s_f, s_f, c_f, c_f, m_f, m_f, e_f, e_f, r_f, r_f, bounded)

    rows = db().execute(query, params).fetchall()
    return [_hydrate_question(r) for r in rows]


def approve_selected_drafts(ids, *, reviewer):
    """Sign off only the selected platform drafts. Fail atomically on stale selections."""
    if not has_platform_role(reviewer, CONTENT_ADMIN_ROLES):
        raise PermissionError("A content reviewer is required.")
    if not 1 <= len(ids) <= 500 or len(set(ids)) != len(ids) or any(
            type(i) is not int or not 0 < i < 2**63 for i in ids):
        raise ValueError("Select between 1 and 500 different draft questions.")
    now = db().ts(utc_now())
    with db().transaction():
        if db().postgres:
            statement = (
                "UPDATE questions SET review_status='reviewed', reviewed_by_user_id=?, "
                "reviewed_at=?, updated_at=? WHERE scope='platform' AND institute_id IS NULL "
                "AND review_status='draft' AND id = ANY(?::bigint[]) RETURNING id"
            )
            selected = ids
        else:
            statement = (
                "UPDATE questions SET review_status='reviewed', reviewed_by_user_id=?, "
                "reviewed_at=?, updated_at=? WHERE scope='platform' AND institute_id IS NULL "
                "AND review_status='draft' AND id IN (SELECT value FROM json_each(?)) RETURNING id"
            )
            selected = json.dumps(ids)
        changed = db().execute(statement, (reviewer["id"], now, now, selected)).fetchall()
        if len(changed) != len(ids):
            raise ValueError("The selection has changed. Refresh the list and review it again.")
        record_audit_event(
            action="question.batch_reviewed", target_type="question_batch",
            target_id=secrets.token_hex(12), actor_user_id=reviewer["id"],
            metadata={"question_ids": sorted(ids), "count": len(ids),
                      "previous_status": "draft", "new_status": "reviewed"},
            connection=db(),
        )


def query_reviewed_pool(
    *,
    level: str,
    subject: str,
    chapters: list[str] | None = None,
    medium: str = "English Medium",
    edition: str = "",
    institute_id: int | None = None,
) -> dict:
    """Return reviewed-only questions strictly matching actual chapter, medium, and edition metadata."""
    l_f = str(level or "").strip()
    s_f = str(subject or "").strip()
    m_f = str(medium or "").strip()
    e_f = str(edition or "").strip()
    selected = {str(c).strip() for c in (chapters or []) if str(c).strip()} or None

    if institute_id is not None:
        rows = db().execute(
            "SELECT q.*, b.title AS source_book_title, b.edition AS source_edition, u.email AS reviewer_email "
            "FROM questions q "
            "LEFT JOIN library_books b ON b.id = q.source_book_id "
            "LEFT JOIN users u ON u.id = q.reviewed_by_user_id "
            "WHERE q.review_status = 'reviewed' "
            "AND ((q.scope = 'platform' AND q.institute_id IS NULL) "
            "     OR (q.scope = 'institute' AND q.institute_id = ?)) "
            "AND q.level = ? AND q.subject = ? "
            "AND (? = '' OR q.medium = ?) "
            "AND (? = '' OR q.textbook_edition = ?) "
            "ORDER BY q.id DESC",
            (int(institute_id), l_f, s_f, m_f, m_f, e_f, e_f),
        ).fetchall()
    else:
        rows = db().execute(
            "SELECT q.*, b.title AS source_book_title, b.edition AS source_edition, u.email AS reviewer_email "
            "FROM questions q "
            "LEFT JOIN library_books b ON b.id = q.source_book_id "
            "LEFT JOIN users u ON u.id = q.reviewed_by_user_id "
            "WHERE q.review_status = 'reviewed' "
            "AND q.scope = 'platform' AND q.institute_id IS NULL "
            "AND q.level = ? AND q.subject = ? "
            "AND (? = '' OR q.medium = ?) "
            "AND (? = '' OR q.textbook_edition = ?) "
            "ORDER BY q.id DESC",
            (l_f, s_f, m_f, m_f, e_f, e_f),
        ).fetchall()

    pool = {"mcq": [], "short": [], "long": []}
    approved_ids = None
    if current_app.config.get('CURRENT_TEXTBOOKS_ONLY'):
        from .edition_policy import current_book_ids
        approved_ids = current_book_ids(l_f, s_f, m_f, e_f)
    for r in rows:
        q = _hydrate_question(r)
        if approved_ids is not None:
            if q['source_book_id'] not in approved_ids or not q['source_page_ref']:
                continue
            if q['textbook_edition'] != q['source_edition']:
                continue
        if selected is not None and q["chapter"] not in selected:
            continue
        pool[q["kind"]].append(q)
    return pool


def generate_reviewed_paper(
    *,
    level: str,
    subject: str,
    chapters: list[str] | None = None,
    mcq_count: int = 10,
    mcq_marks: int = 1,
    short_count: int = 10,
    short_marks: int = 2,
    long_count: int = 3,
    long_marks: int = 5,
    school: str = "ITONIX Test Studio",
    title: str = "Chapter Wise Assessment",
    board: str | None = None,
    medium: str = "English Medium",
    edition: str = "",
    time_allowed: int = 90,
    passing: int = 40,
    institute_id: int | None = None,
    shuffle_options: bool = True,
) -> dict:
    """Assemble a paper strictly from reviewed questions; reports shortages without silent filler."""
    if level not in LEVEL_ORDER or subject not in subjects_of(level):
        raise ValueError("Choose a valid class/level and subject.")
    all_ch = chapters_of(level, subject)
    chosen_chapters = list(dict.fromkeys(chapters)) if chapters is not None else list(all_ch)
    if not chosen_chapters or any(ch not in all_ch for ch in chosen_chapters):
        raise ValueError("Choose valid chapters from the selected subject syllabus.")
    if mcq_count + short_count + long_count == 0:
        raise ValueError("Please request at least one question.")

    pool = query_reviewed_pool(
        level=level, subject=subject, chapters=chosen_chapters,
        medium=medium, edition=edition, institute_id=institute_id,
    )
    shortages = {}
    for kind, want in (("mcq", mcq_count), ("short", short_count), ("long", long_count)):
        avail = len(pool[kind])
        if avail < want:
            shortages[kind] = {"requested": want, "available": avail, "missing": want - avail}
    if shortages:
        parts = [
            f"{k.upper()}: requested {v['requested']}, only {v['available']} reviewed available"
            for k, v in shortages.items()
        ]
        raise ReviewedShortageError(
            "Insufficient reviewed textbook questions for the selected chapter/medium/edition filters ("
            + "; ".join(parts)
            + "). No generic fallback questions were inserted.",
            shortages,
        )

    picked_mcqs = []
    for idx, q in enumerate(shuffled(pool["mcq"])[:mcq_count]):
        opts = shuffled(q["options"]) if shuffle_options else list(q["options"])
        picked_mcqs.append({
            "id": f"mcq-{idx + 1}-{secrets.token_hex(4)}",
            "text": q["prompt_text"],
            "options": opts,
            "answer": q["correct_answer"],
            "marks": mcq_marks,
            "source_id": f"q:{q['id']}",
            "provenance": "reviewed_bank",
            "chapter": q["chapter"],
            "textbook_edition": q["textbook_edition"],
            "source_book_id": q["source_book_id"],
            "source_page_ref": q["source_page_ref"],
            "modified": False,
            "verified": True,
        })

    short_items = []
    for idx, q in enumerate(shuffled(pool["short"])[:short_count]):
        short_items.append({
            "id": f"short-{idx + 1}-{secrets.token_hex(4)}",
            "text": q["prompt_text"],
            "marks": short_marks,
            "source_id": f"q:{q['id']}",
            "provenance": "reviewed_bank",
            "chapter": q["chapter"],
            "textbook_edition": q["textbook_edition"],
            "source_book_id": q["source_book_id"],
            "source_page_ref": q["source_page_ref"],
            "modified": False,
            "verified": True,
        })

    long_items = []
    for idx, q in enumerate(shuffled(pool["long"])[:long_count]):
        long_items.append({
            "id": f"long-{idx + 1}-{secrets.token_hex(4)}",
            "text": q["prompt_text"],
            "marks": long_marks,
            "source_id": f"q:{q['id']}",
            "provenance": "reviewed_bank",
            "chapter": q["chapter"],
            "textbook_edition": q["textbook_edition"],
            "source_book_id": q["source_book_id"],
            "source_page_ref": q["source_page_ref"],
            "modified": False,
            "verified": True,
        })

    board_val = board or boards_for(level)[0]
    paper = {
        "school": school or "ITONIX Test Studio",
        "title": title or "Chapter Wise Assessment",
        "board": board_val,
        "medium": medium,
        "edition": edition,
        "generation_mode": "reviewed_only",
        "cls": level,
        "clsLabel": level_label(level),
        "subject": subject,
        "chapters": chosen_chapters,
        "mcqs": picked_mcqs,
        "shorts": [it["text"] for it in short_items],
        "short_items": short_items,
        "longs": [it["text"] for it in long_items],
        "long_items": long_items,
        "mcqMarks": mcq_marks,
        "shortMarks": short_marks,
        "longMarks": long_marks,
        "time": time_allowed,
        "passing": passing,
        "notes": ["Reviewed question-bank paper. Filtered strictly by chapter, medium, and edition metadata."],
    }
    paper["mcqTotalMarks"] = sum(q["marks"] for q in picked_mcqs)
    paper["shortTotalMarks"] = sum(it["marks"] for it in short_items)
    paper["longTotalMarks"] = sum(it["marks"] for it in long_items)
    paper["marks"] = paper["mcqTotalMarks"] + paper["shortTotalMarks"] + paper["longTotalMarks"]
    return paper

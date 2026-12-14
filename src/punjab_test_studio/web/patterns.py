"""Configurable Paper Pattern Builder with attempt-any rules, chapter weightings, and validation."""

import json

from ..core.catalog import boards_for, chapters_of, subjects_of
from ..core.constants import LEVEL_ORDER

from .database import db
from .institutes import get_active_membership
from .permissions import INSTITUTE_ROLE_COORDINATOR, INSTITUTE_ROLE_OWNER
from .time_utils import format_display_time, utc_now

VALID_SECTION_KINDS = ("mcq", "short", "long")
MAX_SECTION_PRINT = {"mcq": 100, "short": 100, "long": 40}


def whole_number(value):
    """Reject JSON booleans/fractions instead of silently truncating marks."""
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError("Counts and marks must be whole numbers.")
    return int(value)


def validate_pattern_definition(level: str, subject: str, definition: dict) -> dict:
    """Validate sections, attempt-any rules, marks calculation, and chapter allocations."""
    if level not in LEVEL_ORDER or subject not in subjects_of(level):
        raise ValueError("Select a valid class/level and subject for the pattern.")
    if not isinstance(definition, dict):
        raise ValueError("Pattern definition must be an object.")
    raw_sections = definition.get("sections")
    if not isinstance(raw_sections, list) or not raw_sections:
        raise ValueError("Pattern must include at least one section.")

    valid_chapters = set(chapters_of(level, subject))
    normalized_sections = []
    seen_kinds = set()
    total_marks = 0
    total_printed = 0

    for idx, sec in enumerate(raw_sections):
        if not isinstance(sec, dict):
            raise ValueError(f"Section #{idx + 1} must be an object.")
        kind = str(sec.get("kind") or "").strip().lower()
        if kind not in VALID_SECTION_KINDS:
            raise ValueError(f"Section #{idx + 1} kind must be mcq, short, or long.")
        if kind in seen_kinds:
            raise ValueError(f"Duplicate section kind {kind!r} in pattern.")
        seen_kinds.add(kind)

        try:
            print_count = whole_number(sec.get("print_count", 0))
            attempt_count = whole_number(sec.get("attempt_count", print_count))
            marks_each = whole_number(sec.get("marks_each", 1 if kind == "mcq" else (2 if kind == "short" else 5)))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Section {kind} counts and marks must be whole numbers.") from exc

        if print_count < 0 or print_count > MAX_SECTION_PRINT[kind]:
            raise ValueError(f"Section {kind} print_count must be between 0 and {MAX_SECTION_PRINT[kind]}.")
        if attempt_count < 0:
            raise ValueError(f"Section {kind} attempt_count cannot be negative.")
        if attempt_count > print_count:
            raise ValueError(
                f"Section {kind}: attempt count ({attempt_count}) cannot exceed printed count ({print_count})."
            )
        if print_count > 0 and attempt_count == 0:
            raise ValueError(f"Section {kind}: attempt count must be at least 1 when printing questions.")
        if not 1 <= marks_each <= 100:
            raise ValueError(f"Section {kind}: marks_each must be between 1 and 100.")

        # Guard against ambiguous optional questions with unequal marks unless explicit marking rule exists.
        item_marks = sec.get("item_marks")
        marking_rule = str(sec.get("marking_rule") or "").strip()
        if item_marks is not None:
            if not isinstance(item_marks, list) or len(item_marks) != print_count:
                raise ValueError(f"Section {kind}: item_marks length must equal print_count.")
            if any(whole_number(mark) != marks_each for mark in item_marks):
                raise ValueError("Pattern questions must use marks_each uniformly; custom per-question scoring is not supported.")

        # Validate chapter allocations if supplied.
        raw_alloc = sec.get("chapter_allocations") or {}
        if not isinstance(raw_alloc, dict):
            raise ValueError(f"Section {kind}: chapter_allocations must be a mapping of chapter -> count.")
        clean_alloc = {}
        alloc_sum = 0
        for ch, cnt in raw_alloc.items():
            if ch not in valid_chapters:
                raise ValueError(f"Section {kind}: chapter {ch!r} is not in {subject} syllabus.")
            try:
                c_int = whole_number(cnt)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Chapter allocation for {ch!r} must be a whole number.") from exc
            if c_int < 0:
                raise ValueError(f"Chapter allocation for {ch!r} cannot be negative.")
            if c_int > 0:
                clean_alloc[ch] = c_int
                alloc_sum += c_int
        if alloc_sum > print_count:
            raise ValueError(
                f"Section {kind}: chapter allocation sum ({alloc_sum}) exceeds printed count ({print_count})."
            )

        # Marks MUST be calculated from required attempts, never printed count!
        section_marks = attempt_count * marks_each
        total_marks += section_marks
        total_printed += print_count
        default_title = {
            "mcq": "SECTION A · OBJECTIVE",
            "short": "SECTION B · SHORT ANSWERS",
            "long": "SECTION C · EXTENDED ANSWERS",
        }[kind]
        normalized_sections.append({
            "kind": kind,
            "title": str(sec.get("title") or default_title).strip()[:120],
            "print_count": print_count,
            "attempt_count": attempt_count,
            "compulsory": attempt_count == print_count,
            "marks_each": marks_each,
            "section_marks": section_marks,
            "marking_rule": marking_rule[:300],
            "chapter_allocations": clean_alloc,
        })

    if total_printed == 0:
        raise ValueError("Pattern must print at least one question.")

    return {
        "sections": normalized_sections,
        "total_marks": total_marks,
    }


def _hydrate_pattern(row) -> dict:
    item = dict(row)
    item["definition"] = json.loads(item["definition_json"])
    item["total_marks"] = item["definition"].get("total_marks", 0)
    item["updated_display"] = format_display_time(item.get("updated_at"))
    return item


def create_pattern(payload: dict, *, user, institute_id: int | None = None) -> dict:
    name = str(payload.get("name") or "").strip()
    if not 2 <= len(name) <= 120:
        raise ValueError("Pattern name must be between 2 and 120 characters.")
    level = str(payload.get("level") or "").strip()
    subject = str(payload.get("subject") or "").strip()
    medium = str(payload.get("medium") or "English Medium").strip()[:64]
    board = str(payload.get("board") or (boards_for(level)[0] if level in LEVEL_ORDER else "")).strip()[:120]
    exam_year = str(payload.get("exam_year") or "").strip()[:32]
    try:
        time_allowed = int(payload.get("time_allowed", 90))
        passing = int(payload.get("passing_percent", 40))
    except (TypeError, ValueError) as exc:
        raise ValueError("Time allowed and passing percent must be whole numbers.") from exc
    if not 1 <= time_allowed <= 600:
        raise ValueError("Time allowed must be between 1 and 600 minutes.")
    if not 1 <= passing <= 100:
        raise ValueError("Passing percent must be between 1 and 100.")

    scope = "institute" if institute_id is not None else "personal"
    if scope == "institute":
        m = get_active_membership(user["id"], int(institute_id))
        if m is None or m["role"] not in (INSTITUTE_ROLE_OWNER, INSTITUTE_ROLE_COORDINATOR):
            raise PermissionError("Only institute owners or coordinators can save institute patterns.")
        institute_id = int(institute_id)

    definition = validate_pattern_definition(level, subject, payload.get("definition") or payload)
    now_dt = utc_now()
    with db().transaction():
        row = db().execute(
            "INSERT INTO paper_patterns("
            "scope, owner_user_id, institute_id, name, level, subject, medium, board, exam_year, "
            "time_allowed, passing_percent, definition_json, is_verified_board_pattern, created_at, updated_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?) RETURNING id",
            (
                scope, user["id"], institute_id, name, level, subject, medium, board, exam_year,
                time_allowed, passing, json.dumps(definition, ensure_ascii=False),
                db().ts(now_dt), db().ts(now_dt),
            ),
        ).fetchone()
        created = db().execute("SELECT * FROM paper_patterns WHERE id=?", (row["id"],)).fetchone()
    return _hydrate_pattern(created)


def get_pattern(pattern_id: int, *, user) -> dict:
    row = db().execute("SELECT * FROM paper_patterns WHERE id=?", (pattern_id,)).fetchone()
    if row is None:
        raise KeyError(pattern_id)
    if row["scope"] == "personal" and row["owner_user_id"] != user["id"]:
        raise KeyError(pattern_id)
    if row["scope"] == "institute":
        if not row["institute_id"] or get_active_membership(user["id"], row["institute_id"]) is None:
            raise KeyError(pattern_id)
    return _hydrate_pattern(row)


def list_patterns(*, user, institute_id: int | None = None) -> list[dict]:
    if institute_id is not None:
        if get_active_membership(user["id"], institute_id) is None:
            raise PermissionError("Institute access denied.")
        rows = db().execute(
            "SELECT * FROM paper_patterns WHERE institute_id=? OR (scope='platform') ORDER BY id DESC LIMIT 100",
            (institute_id,),
        ).fetchall()
    else:
        rows = db().execute(
            "SELECT * FROM paper_patterns WHERE (owner_user_id=? AND institute_id IS NULL) OR (scope='platform') ORDER BY id DESC LIMIT 100",
            (user["id"],),
        ).fetchall()
    return [_hydrate_pattern(r) for r in rows]


def delete_pattern(pattern_id: int, *, user) -> dict:
    row = db().execute("SELECT * FROM paper_patterns WHERE id=?", (pattern_id,)).fetchone()
    if row is None:
        raise KeyError(pattern_id)
    if row["scope"] == "personal":
        if row["owner_user_id"] != user["id"]:
            raise KeyError(pattern_id)
    elif row["scope"] == "institute":
        m = get_active_membership(user["id"], row["institute_id"]) if row["institute_id"] else None
        if m is None or m["role"] not in (INSTITUTE_ROLE_OWNER, INSTITUTE_ROLE_COORDINATOR):
            raise PermissionError("Only institute owners or coordinators can delete institute patterns.")
    else:
        raise PermissionError("Platform patterns cannot be deleted here.")
    with db().transaction():
        db().execute("DELETE FROM paper_patterns WHERE id=?", (pattern_id,))
    return {"id": pattern_id, "name": row["name"]}

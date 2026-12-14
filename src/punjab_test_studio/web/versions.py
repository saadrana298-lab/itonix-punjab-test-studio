"""Multi-version A/B/C paper generation with pattern rules, aligned answer keys, and immutable sets."""

from copy import deepcopy
import json
import random
import secrets
from flask import current_app

from ..core.catalog import boards_for, chapters_of, level_label
from ..core.engine import generate_paper
from ..core.helpers import shuffled

from .database import db
from .institutes import get_active_membership
from .papers import normalize_snapshot
from .patterns import validate_pattern_definition
from .questions_bank import ReviewedShortageError, query_reviewed_pool
from .time_utils import format_display_time, utc_now

VERSION_LABELS = ("A", "B", "C")


def _apply_pattern_metadata(
    paper: dict,
    pattern_def: dict,
    *,
    version_label: str,
    exam_year: str = "",
    show_marking_table: bool = False,
    branding: dict | None = None,
) -> dict:
    """Attach section attempt-any rules, required-attempt marks, version label, branding, and marking-table toggle."""
    snap = normalize_snapshot(paper)
    sec_by_kind = {s["kind"]: s for s in pattern_def["sections"]}

    mcq_sec = sec_by_kind.get("mcq")
    short_sec = sec_by_kind.get("short")
    long_sec = sec_by_kind.get("long")

    section_rules = {}
    total_marks = 0
    for kind, sec, items_key, total_key, default_key in (
        ("mcq", mcq_sec, "mcqs", "mcqTotalMarks", "mcqMarks"),
        ("short", short_sec, "short_items", "shortTotalMarks", "shortMarks"),
        ("long", long_sec, "long_items", "longTotalMarks", "longMarks"),
    ):
        printed = len(snap[items_key])
        if sec and printed > 0:
            attempt = min(sec["attempt_count"], printed)
            marks_each = sec["marks_each"]
            sec_total = attempt * marks_each
            snap[default_key] = marks_each
            for it in snap[items_key]:
                it["marks"] = marks_each
            snap[total_key] = sec_total
            section_rules[kind] = {
                "title": sec["title"],
                "print_count": printed,
                "attempt_count": attempt,
                "compulsory": attempt == printed,
                "marks_each": marks_each,
                "section_marks": sec_total,
                "marking_rule": sec.get("marking_rule", ""),
            }
            total_marks += sec_total
        else:
            snap[total_key] = 0

    snap["section_rules"] = section_rules
    snap["marks"] = total_marks
    snap["version_label"] = version_label
    snap["show_marking_table"] = bool(show_marking_table)
    if branding is not None:
        snap["branding"] = branding
        if branding.get("is_custom") and branding.get("display_name"):
            snap["school"] = branding["display_name"]
    if exam_year:
        snap["exam_year"] = exam_year
    return snap


def _build_reviewed_with_allocations(
    *,
    level: str,
    subject: str,
    chapters: list[str],
    medium: str,
    edition: str,
    institute_id: int | None,
    pattern_def: dict,
    version_count: int,
    use_alternate_questions: bool,
    school: str,
    title: str,
    board: str,
    time_allowed: int,
    passing: int,
    exam_year: str,
) -> list[dict]:
    """Generate 1..3 reviewed-only papers respecting exact chapter allocations & optional alternate pools."""
    pool = query_reviewed_pool(
        level=level, subject=subject, chapters=chapters,
        medium=medium, edition=edition, institute_id=institute_id,
    )
    sec_by_kind = {s["kind"]: s for s in pattern_def["sections"]}
    shortages = {}
    multiplier = version_count if use_alternate_questions else 1

    for kind in ("mcq", "short", "long"):
        sec = sec_by_kind.get(kind)
        if not sec or sec["print_count"] == 0:
            continue
        need_total = sec["print_count"] * multiplier
        avail_total = len(pool[kind])
        if avail_total < need_total:
            shortages[kind] = {"requested": need_total, "available": avail_total, "missing": need_total - avail_total}
        for ch, ch_cnt in (sec.get("chapter_allocations") or {}).items():
            ch_avail = len([q for q in pool[kind] if q["chapter"] == ch])
            ch_need = ch_cnt * multiplier
            if ch_avail < ch_need:
                shortages[f"{kind}:{ch}"] = {"requested": ch_need, "available": ch_avail, "missing": ch_need - ch_avail}

    if shortages:
        parts = [f"{k}: need {v['requested']}, available {v['available']}" for k, v in shortages.items()]
        raise ReviewedShortageError(
            "Insufficient reviewed questions for this pattern/chapter allocation (" + "; ".join(parts) + ").",
            shortages,
        )

    def _pick_for_section(kind: str, sec: dict, used_ids: set):
        picked = []
        picked_ids = set()
        candidates = [q for q in shuffled(pool[kind]) if q["id"] not in used_ids]
        # 1. Satisfy explicit chapter allocations first.
        for ch, cnt in (sec.get("chapter_allocations") or {}).items():
            ch_cands = [q for q in candidates if q["chapter"] == ch and q["id"] not in picked_ids]
            for q in ch_cands[:cnt]:
                picked.append(q)
                picked_ids.add(q["id"])
        # 2. Fill remaining printed slots from remaining candidates.
        rem = sec["print_count"] - len(picked)
        if rem > 0:
            for q in candidates:
                if q["id"] not in picked_ids:
                    picked.append(q)
                    picked_ids.add(q["id"])
                    if len(picked) >= sec["print_count"]:
                        break
        return picked

    def _to_paper(v_label: str, chosen_by_kind: dict) -> dict:
        mcqs = []
        for idx, q in enumerate(shuffled(chosen_by_kind.get("mcq", []))):
            opts = shuffled(q["options"])
            mcqs.append({
                "id": f"mcq-{idx + 1}-{secrets.token_hex(4)}",
                "text": q["prompt_text"],
                "options": opts,
                "answer": q["correct_answer"],
                "marks": sec_by_kind["mcq"]["marks_each"],
                "source_id": f"q:{q['id']}",
                "provenance": "reviewed_bank",
                "chapter": q["chapter"],
                "textbook_edition": q["textbook_edition"],
                "source_book_id": q["source_book_id"],
                "source_page_ref": q["source_page_ref"],
                "modified": False,
                "verified": True,
            })
        short_items = [
            {
                "id": f"short-{idx + 1}-{secrets.token_hex(4)}",
                "text": q["prompt_text"],
                "marks": sec_by_kind["short"]["marks_each"],
                "source_id": f"q:{q['id']}",
                "provenance": "reviewed_bank",
                "chapter": q["chapter"],
                "textbook_edition": q["textbook_edition"],
                "source_book_id": q["source_book_id"],
                "source_page_ref": q["source_page_ref"],
                "modified": False,
                "verified": True,
            }
            for idx, q in enumerate(shuffled(chosen_by_kind.get("short", [])))
        ]
        long_items = [
            {
                "id": f"long-{idx + 1}-{secrets.token_hex(4)}",
                "text": q["prompt_text"],
                "marks": sec_by_kind["long"]["marks_each"],
                "source_id": f"q:{q['id']}",
                "provenance": "reviewed_bank",
                "chapter": q["chapter"],
                "textbook_edition": q["textbook_edition"],
                "source_book_id": q["source_book_id"],
                "source_page_ref": q["source_page_ref"],
                "modified": False,
                "verified": True,
            }
            for idx, q in enumerate(shuffled(chosen_by_kind.get("long", [])))
        ]
        raw = {
            "school": school or "ITONIX Test Studio",
            "title": title or "Chapter Wise Assessment",
            "board": board,
            "medium": medium,
            "edition": edition,
            "generation_mode": "reviewed_only",
            "cls": level,
            "clsLabel": level_label(level),
            "subject": subject,
            "chapters": chapters,
            "mcqs": mcqs,
            "shorts": [it["text"] for it in short_items],
            "short_items": short_items,
            "longs": [it["text"] for it in long_items],
            "long_items": long_items,
            "mcqMarks": sec_by_kind["mcq"]["marks_each"] if "mcq" in sec_by_kind else 1,
            "shortMarks": sec_by_kind["short"]["marks_each"] if "short" in sec_by_kind else 2,
            "longMarks": sec_by_kind["long"]["marks_each"] if "long" in sec_by_kind else 5,
            "time": time_allowed,
            "passing": passing,
            "notes": ["Reviewed question-bank paper."],
        }
        return _apply_pattern_metadata(raw, pattern_def, version_label=v_label, exam_year=exam_year)

    papers = []
    if use_alternate_questions:
        # Allocate explicit chapter quotas across ALL versions FIRST so Version A never starves Version B/C.
        used_ids = set()
        per_version_chosen = [{k: [] for k in ("mcq", "short", "long")} for _ in range(version_count)]
        for kind in ("mcq", "short", "long"):
            sec = sec_by_kind.get(kind)
            if not sec or sec["print_count"] <= 0:
                continue
            candidates = shuffled(pool[kind])
            # Pass 1: explicit chapter allocations across all versions.
            for ch, cnt in (sec.get("chapter_allocations") or {}).items():
                ch_cands = [q for q in candidates if q["chapter"] == ch and q["id"] not in used_ids]
                offset = 0
                for v_idx in range(version_count):
                    chunk = ch_cands[offset:offset + cnt]
                    offset += len(chunk)
                    per_version_chosen[v_idx][kind].extend(chunk)
                    used_ids.update(q["id"] for q in chunk)
            # Pass 2: fill remaining unallocated slots per version from unused pool.
            remaining = [q for q in candidates if q["id"] not in used_ids]
            rem_idx = 0
            for v_idx in range(version_count):
                need = sec["print_count"] - len(per_version_chosen[v_idx][kind])
                if need > 0:
                    chunk = remaining[rem_idx:rem_idx + need]
                    rem_idx += len(chunk)
                    per_version_chosen[v_idx][kind].extend(chunk)
                    used_ids.update(q["id"] for q in chunk)
        for v_idx in range(version_count):
            papers.append(_to_paper(VERSION_LABELS[v_idx], per_version_chosen[v_idx]))
    else:
        # Same reviewed base questions shuffled in order and MCQ option order per version!
        base_chosen = {}
        for kind in ("mcq", "short", "long"):
            sec = sec_by_kind.get(kind)
            if sec and sec["print_count"] > 0:
                base_chosen[kind] = _pick_for_section(kind, sec, set())
        for v_idx in range(version_count):
            papers.append(_to_paper(VERSION_LABELS[v_idx], base_chosen))
    return papers


def _shuffle_version_from_base(base_paper: dict, version_label: str, pattern_def: dict, exam_year: str) -> dict:
    """Create a distinct shuffled version (question order + MCQ options) with aligned answer key."""
    snap = deepcopy(normalize_snapshot(base_paper))
    rng = random.SystemRandom()
    if snap["mcqs"]:
        order = list(range(len(snap["mcqs"])))
        rng.shuffle(order)
        new_mcqs = []
        for idx in order:
            q = deepcopy(snap["mcqs"][idx])
            opts = list(q["options"])
            rng.shuffle(opts)
            q["options"] = opts
            # Correct answer stays exact string matching its new option slot!
            if q["answer"] not in q["options"]:
                raise ValueError("MCQ answer alignment failed during version shuffle.")
            new_mcqs.append(q)
        snap["mcqs"] = new_mcqs
    if snap["short_items"]:
        order = list(range(len(snap["short_items"])))
        rng.shuffle(order)
        snap["short_items"] = [snap["short_items"][i] for i in order]
        snap["shorts"] = [it["text"] for it in snap["short_items"]]
    if snap["long_items"]:
        order = list(range(len(snap["long_items"])))
        rng.shuffle(order)
        snap["long_items"] = [snap["long_items"][i] for i in order]
        snap["longs"] = [it["text"] for it in snap["long_items"]]
    return _apply_pattern_metadata(snap, pattern_def, version_label=version_label, exam_year=exam_year)


def generate_paper_set(
    *,
    user,
    level: str,
    subject: str,
    chapters: list[str] | None,
    pattern_def: dict,
    version_count: int = 1,
    generation_mode: str = "legacy_practice",
    use_alternate_questions: bool = False,
    school: str = "ITONIX Test Studio",
    title: str = "Chapter Wise Assessment",
    board: str | None = None,
    medium: str = "English Medium",
    edition: str = "",
    exam_year: str = "",
    time_allowed: int = 90,
    passing: int = 40,
    institute_id: int | None = None,
    pattern_id: int | None = None,
    show_marking_table: bool = False,
    branding: dict | None = None,
) -> dict:
    """Generate and persist 1..3 immutable paper versions (A/B/C) inside a paper_set."""
    if generation_mode not in ('reviewed_only', 'legacy_practice'):
        raise ValueError('Select a valid generation mode.')
    if current_app.config.get('CURRENT_TEXTBOOKS_ONLY') and generation_mode != 'reviewed_only':
        raise ValueError('Only reviewed questions from approved current textbooks are enabled. Select reviewed-only mode.')
    if not isinstance(version_count, int) or not 1 <= version_count <= 3:
        raise ValueError("version_count must be 1, 2, or 3 (Versions A, B, C).")
    if not isinstance(time_allowed, int) or not 1 <= time_allowed <= 600:
        raise ValueError("time must be between 1 and 600 minutes.")
    if not isinstance(passing, int) or not 1 <= passing <= 100:
        raise ValueError("passing percentage must be between 1 and 100.")
    school = str(school or "ITONIX Test Studio").strip()[:160] or "ITONIX Test Studio"
    title = str(title or "Chapter Wise Assessment").strip()[:160] or "Chapter Wise Assessment"

    validated_pattern = validate_pattern_definition(level, subject, pattern_def)
    all_ch = chapters_of(level, subject)
    chosen_chapters = list(dict.fromkeys(chapters)) if chapters is not None else list(all_ch)
    if not chosen_chapters or any(ch not in all_ch for ch in chosen_chapters):
        raise ValueError("Choose chapters from the selected subject syllabus.")
    board_val = board or boards_for(level)[0]

    sec_by_kind = {s["kind"]: s for s in validated_pattern["sections"]}
    mcq_cnt = sec_by_kind["mcq"]["print_count"] if "mcq" in sec_by_kind else 0
    short_cnt = sec_by_kind["short"]["print_count"] if "short" in sec_by_kind else 0
    long_cnt = sec_by_kind["long"]["print_count"] if "long" in sec_by_kind else 0
    mcq_m = sec_by_kind["mcq"]["marks_each"] if "mcq" in sec_by_kind else 1
    short_m = sec_by_kind["short"]["marks_each"] if "short" in sec_by_kind else 2
    long_m = sec_by_kind["long"]["marks_each"] if "long" in sec_by_kind else 5

    if generation_mode == "reviewed_only":
        raw_versions = _build_reviewed_with_allocations(
            level=level, subject=subject, chapters=chosen_chapters,
            medium=medium, edition=edition, institute_id=institute_id,
            pattern_def=validated_pattern, version_count=version_count,
            use_alternate_questions=use_alternate_questions,
            school=school, title=title, board=board_val,
            time_allowed=time_allowed, passing=passing, exam_year=exam_year,
        )
        version_papers = [
            _apply_pattern_metadata(
                vp, validated_pattern,
                version_label=(VERSION_LABELS[i] if version_count > 1 else ""),
                exam_year=exam_year, show_marking_table=show_marking_table, branding=branding,
            )
            for i, vp in enumerate(raw_versions)
        ]
    else:
        base = generate_paper(
            level=level, subject=subject, chapters=chosen_chapters,
            mcq_count=mcq_cnt, mcq_marks=mcq_m,
            short_count=short_cnt, short_marks=short_m,
            long_count=long_cnt, long_marks=long_m,
            school=school, title=title, board=board_val, medium=medium,
            time_allowed=time_allowed, passing=passing,
        )
        base["generation_mode"] = "legacy_practice"
        version_papers = []
        for v_idx in range(version_count):
            lbl = VERSION_LABELS[v_idx] if version_count > 1 else ""
            if v_idx == 0:
                version_papers.append(_apply_pattern_metadata(
                    base, validated_pattern, version_label=lbl, exam_year=exam_year,
                    show_marking_table=show_marking_table, branding=branding,
                ))
            else:
                shuffled_p = _shuffle_version_from_base(base, lbl, validated_pattern, exam_year)
                version_papers.append(_apply_pattern_metadata(
                    shuffled_p, validated_pattern, version_label=lbl, exam_year=exam_year,
                    show_marking_table=show_marking_table, branding=branding,
                ))

    # Persist parent paper_set and independent immutable paper_documents atomically in one transaction.
    set_public_id = secrets.token_urlsafe(16)
    now_dt = utc_now()
    docs = []
    with db().transaction():
        set_row = db().execute(
            "INSERT INTO paper_sets(public_id, owner_user_id, institute_id, pattern_id, version_count, generation_mode, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id",
            (set_public_id, user["id"], institute_id, pattern_id, version_count, generation_mode, db().ts(now_dt)),
        ).fetchone()
        set_id = set_row["id"]

        for idx, p_snap in enumerate(version_papers):
            v_lbl = VERSION_LABELS[idx] if version_count > 1 else ""
            snap = normalize_snapshot(p_snap)
            doc_public_id = secrets.token_urlsafe(16)
            doc_row = db().execute(
                "INSERT INTO paper_documents("
                "public_id, owner_user_id, institute_id, status, current_revision, "
                "title, level, subject, board, medium, total_marks, replace_count, "
                "paper_set_id, version_label, show_marking_table, branding_snapshot_json, "
                "created_at, updated_at"
                ") VALUES (?, ?, ?, 'draft', 1, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?) RETURNING id",
                (
                    doc_public_id, user["id"], institute_id,
                    snap["title"][:160], snap["cls"], snap["subject"],
                    snap["board"], snap["medium"], snap["marks"],
                    set_id, v_lbl, 1 if show_marking_table else 0,
                    json.dumps(branding or {}, ensure_ascii=False),
                    db().ts(now_dt), db().ts(now_dt),
                ),
            ).fetchone()
            doc_id = doc_row["id"]
            db().execute(
                "INSERT INTO paper_revisions("
                "paper_document_id, revision_no, snapshot_json, edited_by_user_id, change_summary, created_at"
                ") VALUES (?, 1, ?, ?, ?, ?)",
                (
                    doc_id, json.dumps(snap, ensure_ascii=False), user["id"],
                    f"Initial generation{(' (Version ' + v_lbl + ')') if v_lbl else ''}",
                    db().ts(now_dt),
                ),
            )
            docs.append({
                "id": doc_id,
                "public_id": doc_public_id,
                "owner_user_id": user["id"],
                "institute_id": institute_id,
                "status": "draft",
                "revision": 1,
                "current_revision": 1,
                "replace_count": 0,
                "title": snap["title"][:160],
                "level": snap["cls"],
                "subject": snap["subject"],
                "total_marks": snap["marks"],
                "paper_set_id": set_id,
                "version_label": v_lbl,
                "paper": snap,
            })

    return {
        "set_id": set_id,
        "set_public_id": set_public_id,
        "version_count": version_count,
        "documents": docs,
    }


def get_paper_set_versions(paper_set_id: int, *, user) -> list[dict]:
    """Return sibling version summaries (A/B/C) for a paper_set if caller is authorized."""
    s_row = db().execute("SELECT * FROM paper_sets WHERE id=?", (paper_set_id,)).fetchone()
    if s_row is None:
        return []
    if s_row["institute_id"] is None:
        if s_row["owner_user_id"] != user["id"]:
            return []
    else:
        if get_active_membership(user["id"], s_row["institute_id"]) is None:
            return []
    rows = db().execute(
        "SELECT id, public_id, version_label, status, current_revision, total_marks, updated_at "
        "FROM paper_documents WHERE paper_set_id=? ORDER BY version_label, id",
        (paper_set_id,),
    ).fetchall()
    return [dict(r, updated_display=format_display_time(r["updated_at"])) for r in rows]


def get_paper_set_by_public_id(set_public_id: str, *, user) -> dict:
    s_row = db().execute("SELECT * FROM paper_sets WHERE public_id=?", (set_public_id,)).fetchone()
    if s_row is None:
        raise KeyError(set_public_id)
    if s_row["institute_id"] is None:
        if s_row["owner_user_id"] != user["id"]:
            raise KeyError(set_public_id)
    else:
        if get_active_membership(user["id"], s_row["institute_id"]) is None:
            raise KeyError(set_public_id)
    versions = get_paper_set_versions(s_row["id"], user=user)
    return {
        "id": s_row["id"],
        "public_id": s_row["public_id"],
        "version_count": s_row["version_count"],
        "generation_mode": s_row["generation_mode"],
        "versions": versions,
    }

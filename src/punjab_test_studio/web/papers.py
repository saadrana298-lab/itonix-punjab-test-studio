"""Persistent paper snapshots, draft/finalized revisions, editing, and optimistic concurrency."""

from copy import deepcopy
import hashlib
import json
import secrets
from flask import current_app

from ..core.engine import fill_pool
from ..core.generators import get_questions
from ..core.helpers import shuffled

from .audit import record_audit_event
from .auth import _check_rate_limit
from .database import db
from .institutes import get_active_membership
from .permissions import INSTITUTE_ROLE_COORDINATOR, INSTITUTE_ROLE_OWNER
from .time_utils import format_display_time, utc_now

DEFAULT_INSTRUCTIONS = (
    "Attempt all questions. Choose one correct option per MCQ. "
    "Write answers on a separate answer sheet. Marks are indicated for each section."
)

MAX_DRAFT_REPLACEMENTS = 15
REPLACE_HOURLY_LIMIT = 25


class RevisionConflictError(ValueError):
    """Raised when an edit targets a stale revision number (HTTP 409)."""


class FinalizedPaperError(ValueError):
    """Raised when attempting to mutate an already-finalized paper."""


class ReplacementRateLimitError(ValueError):
    """Raised when per-draft or hourly single-question replacement limits are exceeded."""


def _source_fingerprint(kind: str, level: str, subject: str, text: str) -> str:
    raw = f"{kind}|{level}|{subject}|{text.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def normalize_snapshot(paper: dict) -> dict:
    """Ensure a paper snapshot has full item provenance, per-item marks, and synced totals."""
    snap = deepcopy(paper)
    level = str(snap.get("cls") or "9")
    subject = str(snap.get("subject") or "")
    mcq_default = max(1, int(snap.get("mcqMarks", 1)))
    short_default = max(1, int(snap.get("shortMarks", 2)))
    long_default = max(1, int(snap.get("longMarks", 5)))
    snap["mcqMarks"] = mcq_default
    snap["shortMarks"] = short_default
    snap["longMarks"] = long_default
    snap["instructions"] = str(snap.get("instructions") or DEFAULT_INSTRUCTIONS).strip()[:1000]

    # Normalize MCQs with provenance, marks, and modified flag.
    norm_mcqs = []
    for idx, q in enumerate(snap.get("mcqs") or []):
        item = dict(q)
        text = str(item.get("text") or "").strip()
        opts = [str(o).strip() for o in (item.get("options") or [])]
        ans = str(item.get("answer") or "").strip()
        q_marks = max(1, int(item.get("marks", mcq_default)))
        item.setdefault("id", f"mcq-{idx + 1}-{secrets.token_hex(4)}")
        item["text"] = text
        item["options"] = opts
        item["answer"] = ans
        item["marks"] = q_marks
        item.setdefault("source_id", _source_fingerprint("mcq", level, subject, text))
        item.setdefault("provenance", "bank")
        item["modified"] = bool(item.get("modified", False))
        item["verified"] = False if item["modified"] else bool(item.get("verified", False))
        norm_mcqs.append(item)
    snap["mcqs"] = norm_mcqs

    # Normalize short_items & keep legacy `shorts` list of strings in strict sync.
    raw_short_items = snap.get("short_items")
    if isinstance(raw_short_items, list) and len(raw_short_items) == len(snap.get("shorts") or []):
        short_items = []
        for idx, it in enumerate(raw_short_items):
            item = dict(it)
            text = str(item.get("text") or "").strip()
            item.setdefault("id", f"short-{idx + 1}-{secrets.token_hex(4)}")
            item["text"] = text
            item["marks"] = max(1, int(item.get("marks", short_default)))
            item.setdefault("source_id", _source_fingerprint("short", level, subject, text))
            item.setdefault("provenance", "bank")
            item["modified"] = bool(item.get("modified", False))
            item["verified"] = False if item["modified"] else bool(item.get("verified", False))
            short_items.append(item)
    else:
        short_items = []
        for idx, text in enumerate(snap.get("shorts") or []):
            clean = str(text).strip()
            short_items.append({
                "id": f"short-{idx + 1}-{secrets.token_hex(4)}",
                "text": clean,
                "marks": short_default,
                "source_id": _source_fingerprint("short", level, subject, clean),
                "provenance": "bank",
                "modified": False,
                "verified": False,
            })
    snap["short_items"] = short_items
    snap["shorts"] = [it["text"] for it in short_items]

    # Normalize long_items & keep legacy `longs` list of strings in strict sync.
    raw_long_items = snap.get("long_items")
    if isinstance(raw_long_items, list) and len(raw_long_items) == len(snap.get("longs") or []):
        long_items = []
        for idx, it in enumerate(raw_long_items):
            item = dict(it)
            text = str(item.get("text") or "").strip()
            item.setdefault("id", f"long-{idx + 1}-{secrets.token_hex(4)}")
            item["text"] = text
            item["marks"] = max(1, int(item.get("marks", long_default)))
            item.setdefault("source_id", _source_fingerprint("long", level, subject, text))
            item.setdefault("provenance", "bank")
            item["modified"] = bool(item.get("modified", False))
            item["verified"] = False if item["modified"] else bool(item.get("verified", False))
            long_items.append(item)
    else:
        long_items = []
        for idx, text in enumerate(snap.get("longs") or []):
            clean = str(text).strip()
            long_items.append({
                "id": f"long-{idx + 1}-{secrets.token_hex(4)}",
                "text": clean,
                "marks": long_default,
                "source_id": _source_fingerprint("long", level, subject, clean),
                "provenance": "bank",
                "modified": False,
                "verified": False,
            })
    snap["long_items"] = long_items
    snap["longs"] = [it["text"] for it in long_items]

    # Synchronize section totals & grand total (respecting attempt-any rules when present).
    rules = snap.get("section_rules") or {}
    if rules.get("mcq") and not rules["mcq"].get("compulsory", True):
        snap["mcqTotalMarks"] = int(rules["mcq"]["attempt_count"]) * int(rules["mcq"]["marks_each"])
    else:
        snap["mcqTotalMarks"] = sum(q["marks"] for q in norm_mcqs)
    if rules.get("short") and not rules["short"].get("compulsory", True):
        snap["shortTotalMarks"] = int(rules["short"]["attempt_count"]) * int(rules["short"]["marks_each"])
    else:
        snap["shortTotalMarks"] = sum(it["marks"] for it in short_items)
    if rules.get("long") and not rules["long"].get("compulsory", True):
        snap["longTotalMarks"] = int(rules["long"]["attempt_count"]) * int(rules["long"]["marks_each"])
    else:
        snap["longTotalMarks"] = sum(it["marks"] for it in long_items)
    snap["marks"] = snap["mcqTotalMarks"] + snap["shortTotalMarks"] + snap["longTotalMarks"]
    return snap


def _can_access_doc(doc_row, user, *, require_edit: bool = False):
    if doc_row["institute_id"] is None:
        if doc_row["owner_user_id"] != user["id"]:
            raise KeyError(doc_row["public_id"])
        return True
    membership = get_active_membership(user["id"], doc_row["institute_id"])
    if membership is None:
        raise KeyError(doc_row["public_id"])
    if require_edit:
        if doc_row["owner_user_id"] != user["id"] and membership["role"] not in (
            INSTITUTE_ROLE_OWNER, INSTITUTE_ROLE_COORDINATOR
        ):
            raise PermissionError("Only the creator or an institute coordinator/owner can modify this paper.")
    return True


def _hydrate_doc(doc_row, rev_row) -> dict:
    snap = normalize_snapshot(json.loads(rev_row["snapshot_json"]))
    return {
        "id": doc_row["id"],
        "public_id": doc_row["public_id"],
        "owner_user_id": doc_row["owner_user_id"],
        "institute_id": doc_row["institute_id"],
        "status": doc_row["status"],
        "revision": doc_row["current_revision"],
        "replace_count": doc_row["replace_count"],
        "replacements_remaining": max(0, MAX_DRAFT_REPLACEMENTS - doc_row["replace_count"]),
        "title": doc_row["title"],
        "level": doc_row["level"],
        "subject": doc_row["subject"],
        "board": doc_row["board"],
        "medium": doc_row["medium"],
        "total_marks": doc_row["total_marks"],
        "paper_set_id": doc_row["paper_set_id"] if "paper_set_id" in doc_row.keys() else None,
        "version_label": doc_row["version_label"] if "version_label" in doc_row.keys() else "",
        "created_display": format_display_time(doc_row["created_at"]),
        "updated_display": format_display_time(doc_row["updated_at"]),
        "finalized_display": format_display_time(doc_row["finalized_at"]),
        "paper": snap,
    }


def create_paper_document(
    paper: dict,
    *,
    owner_user_id: int,
    institute_id: int | None = None,
    status: str = "draft",
    change_summary: str = "Initial generation",
    legacy_paper_id: int | None = None,
) -> dict:
    """Persist an exact immutable paper snapshot as revision 1."""
    snap = normalize_snapshot(paper)
    public_id = secrets.token_urlsafe(18)
    now_dt = utc_now()
    finalized_ts = db().ts(now_dt) if status == "finalized" else None

    with db().transaction():
        row = db().execute(
            "INSERT INTO paper_documents("
            "public_id, owner_user_id, institute_id, status, current_revision, replace_count, "
            "title, level, subject, board, medium, total_marks, legacy_paper_id, "
            "created_at, updated_at, finalized_at"
            ") VALUES (?, ?, ?, ?, 1, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
            (
                public_id, owner_user_id, institute_id, status,
                snap["title"][:160], snap["cls"][:32], snap["subject"][:120],
                snap["board"][:120], snap["medium"][:64], snap["marks"],
                legacy_paper_id, db().ts(now_dt), db().ts(now_dt), finalized_ts,
            ),
        ).fetchone()
        doc_id = row["id"]
        db().execute(
            "INSERT INTO paper_revisions("
            "paper_document_id, revision_no, snapshot_json, edited_by_user_id, change_summary, created_at"
            ") VALUES (?, 1, ?, ?, ?, ?)",
            (doc_id, json.dumps(snap, ensure_ascii=False), owner_user_id, change_summary[:200], db().ts(now_dt)),
        )
        doc_row = db().execute("SELECT * FROM paper_documents WHERE id=?", (doc_id,)).fetchone()
        rev_row = db().execute(
            "SELECT * FROM paper_revisions WHERE paper_document_id=? AND revision_no=1", (doc_id,)
        ).fetchone()
    return _hydrate_doc(doc_row, rev_row)


def get_paper_document(public_id: str, *, user, require_edit: bool = False) -> dict:
    """Load the latest persisted snapshot for ``public_id`` with strict access checks."""
    doc_row = db().execute("SELECT * FROM paper_documents WHERE public_id=?", (public_id,)).fetchone()
    if doc_row is None:
        raise KeyError(public_id)
    _can_access_doc(doc_row, user, require_edit=require_edit)
    rev_row = db().execute(
        "SELECT * FROM paper_revisions WHERE paper_document_id=? AND revision_no=?",
        (doc_row["id"], doc_row["current_revision"]),
    ).fetchone()
    if rev_row is None:
        raise KeyError(public_id)
    return _hydrate_doc(doc_row, rev_row)


def list_workspace_documents(user, *, institute_id: int | None = None) -> list[dict]:
    if institute_id is None:
        rows = db().execute(
            "SELECT * FROM paper_documents WHERE owner_user_id=? AND institute_id IS NULL ORDER BY id DESC LIMIT 200",
            (user["id"],),
        ).fetchall()
    else:
        if get_active_membership(user["id"], institute_id) is None:
            raise PermissionError("Institute access denied.")
        rows = db().execute(
            "SELECT * FROM paper_documents WHERE institute_id=? ORDER BY id DESC LIMIT 200",
            (institute_id,),
        ).fetchall()
    out = []
    for r in rows:
        rev = db().execute(
            "SELECT snapshot_json FROM paper_revisions WHERE paper_document_id=? AND revision_no=?",
            (r["id"], r["current_revision"]),
        ).fetchone()
        snap = json.loads(rev["snapshot_json"]) if rev else {}
        out.append({
            "id": r["id"],
            "public_id": r["public_id"],
            "status": r["status"],
            "revision": r["current_revision"],
            "title": r["title"],
            "level": r["level"],
            "clsLabel": snap.get("clsLabel", r["level"]),
            "subject": r["subject"],
            "total_marks": r["total_marks"],
            "mcq_count": len(snap.get("mcqs") or []),
            "short_count": len(snap.get("shorts") or []),
            "long_count": len(snap.get("longs") or []),
            "updated_display": format_display_time(r["updated_at"]),
            "finalized_display": format_display_time(r["finalized_at"]),
        })
    return out


def list_document_revisions(public_id: str, *, user) -> list[dict]:
    doc_row = db().execute("SELECT * FROM paper_documents WHERE public_id=?", (public_id,)).fetchone()
    if doc_row is None:
        raise KeyError(public_id)
    _can_access_doc(doc_row, user)
    rows = db().execute(
        "SELECT r.revision_no, r.change_summary, r.created_at, u.email AS editor_email, u.name AS editor_name "
        "FROM paper_revisions r LEFT JOIN users u ON u.id = r.edited_by_user_id "
        "WHERE r.paper_document_id=? ORDER BY r.revision_no DESC",
        (doc_row["id"],),
    ).fetchall()
    return [
        {
            "revision_no": r["revision_no"],
            "change_summary": r["change_summary"],
            "editor_email": r["editor_email"],
            "editor_name": r["editor_name"],
            "created_display": format_display_time(r["created_at"]),
        }
        for r in rows
    ]


def _validate_permutation(order, expected_len: int, label: str) -> list[int]:
    if not isinstance(order, list) or len(order) != expected_len:
        raise ValueError(f"{label} must list all {expected_len} item positions.")
    try:
        ints = [int(i) for i in order]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must contain whole-number indices.") from exc
    if sorted(ints) != list(range(expected_len)):
        raise ValueError(f"{label} must be a valid permutation of 0..{expected_len - 1}.")
    return ints


def _validate_marks(val, label: str) -> int:
    if isinstance(val, bool) or isinstance(val, float):
        raise ValueError(f"{label} must be a whole number.")
    try:
        num = int(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a whole number.") from exc
    if not 1 <= num <= 100:
        raise ValueError(f"{label} must be between 1 and 100.")
    return num


def update_draft_document(
    public_id: str,
    *,
    user,
    expected_revision: int,
    updates: dict,
    change_summary: str = "Teacher edited paper",
) -> dict:
    """Apply wording, marks, MCQ option/answer, and reorder edits with optimistic locking (0 credits)."""
    if not isinstance(expected_revision, int) or expected_revision < 1:
        raise ValueError("expected_revision must be a positive integer.")
    if not isinstance(updates, dict):
        raise ValueError("Updates payload must be a JSON object.")

    now_dt = utc_now()
    with db().transaction():
        doc_row = db().execute("SELECT * FROM paper_documents WHERE public_id=?", (public_id,)).fetchone()
        if doc_row is None:
            raise KeyError(public_id)
        db().lock(f"paper:{doc_row['id']}")
        doc_row = db().execute("SELECT * FROM paper_documents WHERE id=?", (doc_row["id"],)).fetchone()
        _can_access_doc(doc_row, user, require_edit=True)
        if doc_row["status"] != "draft":
            raise FinalizedPaperError("Finalized papers are locked and cannot be edited.")
        if doc_row["current_revision"] != expected_revision:
            raise RevisionConflictError(
                f"Paper was updated elsewhere (expected revision {expected_revision}, "
                f"current revision is {doc_row['current_revision']}). Reload before saving."
            )

        rev_row = db().execute(
            "SELECT * FROM paper_revisions WHERE paper_document_id=? AND revision_no=?",
            (doc_row["id"], expected_revision),
        ).fetchone()
        snap = normalize_snapshot(json.loads(rev_row["snapshot_json"]))

        # Metadata fields.
        for key in ("title", "school"):
            if key in updates and updates[key] is not None:
                val = str(updates[key]).strip()
                if not 1 <= len(val) <= 160:
                    raise ValueError(f"{key.capitalize()} must be 1 to 160 characters.")
                snap[key] = val
        if "instructions" in updates and updates["instructions"] is not None:
            val = str(updates["instructions"]).strip()
            if len(val) > 1000:
                raise ValueError("Instructions must be at most 1000 characters.")
            snap["instructions"] = val or DEFAULT_INSTRUCTIONS
        if "time" in updates and updates["time"] is not None:
            try:
                t_val = int(updates["time"])
            except (TypeError, ValueError) as exc:
                raise ValueError("Time allowed must be a whole number.") from exc
            if not 1 <= t_val <= 600:
                raise ValueError("Time allowed must be between 1 and 600 minutes.")
            snap["time"] = t_val
        if "passing" in updates and updates["passing"] is not None:
            try:
                p_val = int(updates["passing"])
            except (TypeError, ValueError) as exc:
                raise ValueError("Passing marks must be a whole number.") from exc
            if not 1 <= p_val <= 100:
                raise ValueError("Passing marks must be between 1 and 100%.")
            snap["passing"] = p_val

        # Section default marks (if updated and individual marks aren't explicitly supplied).
        for field, target_list in (("mcqMarks", "mcqs"), ("shortMarks", "short_items"), ("longMarks", "long_items")):
            if field in updates and updates[field] is not None:
                new_default = _validate_marks(updates[field], field)
                old_default = snap[field]
                snap[field] = new_default
                if new_default != old_default:
                    for it in snap[target_list]:
                        if it["marks"] == old_default:
                            it["marks"] = new_default

        # MCQ wording, options, correct answer, and marks edits.
        if "mcqs" in updates and updates["mcqs"] is not None:
            incoming = updates["mcqs"]
            if not isinstance(incoming, list) or len(incoming) != len(snap["mcqs"]):
                raise ValueError("MCQs update must match the draft's MCQ count.")
            updated_mcqs = []
            for old_q, new_q in zip(snap["mcqs"], incoming):
                if not isinstance(new_q, dict):
                    raise ValueError("Each MCQ entry must be an object.")
                text = str(new_q.get("text") or "").strip()
                if not 1 <= len(text) <= 4000:
                    raise ValueError("MCQ text must be 1 to 4000 characters.")
                opts = new_q.get("options")
                if not isinstance(opts, list) or len(opts) != 4:
                    raise ValueError("Each MCQ must have exactly 4 options.")
                clean_opts = [str(o).strip() for o in opts]
                if any(not o or len(o) > 1000 for o in clean_opts):
                    raise ValueError("All 4 MCQ options must be non-empty.")
                ans = str(new_q.get("answer") or "").strip()
                if ans not in clean_opts:
                    raise ValueError("MCQ correct answer must match one of its 4 options.")
                marks = _validate_marks(new_q.get("marks", old_q["marks"]), "MCQ marks")
                changed_content = (
                    text != old_q["text"]
                    or clean_opts != old_q["options"]
                    or ans != old_q["answer"]
                )
                merged = dict(old_q)
                merged.update(text=text, options=clean_opts, answer=ans, marks=marks)
                if changed_content:
                    merged["modified"] = True
                    merged["verified"] = False
                updated_mcqs.append(merged)
            snap["mcqs"] = updated_mcqs

        # Short & Long question wording and marks edits.
        for payload_key, items_key, label in (
            ("shorts", "short_items", "Short question"),
            ("longs", "long_items", "Long question"),
        ):
            if payload_key in updates and updates[payload_key] is not None:
                incoming = updates[payload_key]
                if not isinstance(incoming, list) or len(incoming) != len(snap[items_key]):
                    raise ValueError(f"{label}s update must match the draft count.")
                updated_items = []
                for old_it, new_val in zip(snap[items_key], incoming):
                    if isinstance(new_val, dict):
                        text = str(new_val.get("text") or "").strip()
                        marks = _validate_marks(new_val.get("marks", old_it["marks"]), f"{label} marks")
                    else:
                        text = str(new_val or "").strip()
                        marks = old_it["marks"]
                    if not 1 <= len(text) <= 4000:
                        raise ValueError(f"{label} text must be 1 to 4000 characters.")
                    merged = dict(old_it)
                    merged.update(text=text, marks=marks)
                    if text != old_it["text"]:
                        merged["modified"] = True
                        merged["verified"] = False
                    updated_items.append(merged)
                snap[items_key] = updated_items

        # Optional reordering permutations.
        if updates.get("mcq_order") is not None:
            perm = _validate_permutation(updates["mcq_order"], len(snap["mcqs"]), "mcq_order")
            snap["mcqs"] = [snap["mcqs"][i] for i in perm]
        if updates.get("short_order") is not None:
            perm = _validate_permutation(updates["short_order"], len(snap["short_items"]), "short_order")
            snap["short_items"] = [snap["short_items"][i] for i in perm]
        if updates.get("long_order") is not None:
            perm = _validate_permutation(updates["long_order"], len(snap["long_items"]), "long_order")
            snap["long_items"] = [snap["long_items"][i] for i in perm]

        # Keep section_rules synchronized with edited marks and guard optional sections.
        rules = snap.get("section_rules")
        if isinstance(rules, dict):
            for kind_key, items_key, default_key in (
                ("mcq", "mcqs", "mcqMarks"),
                ("short", "short_items", "shortMarks"),
                ("long", "long_items", "longMarks"),
            ):
                sec_rule = rules.get(kind_key)
                items = snap.get(items_key) or []
                if not isinstance(sec_rule, dict) or not items:
                    continue
                distinct_marks = {int(it["marks"]) for it in items}
                if not sec_rule.get("compulsory", True):
                    if len(distinct_marks) > 1 and not str(sec_rule.get("marking_rule") or "").strip():
                        raise ValueError(
                            f"Optional {kind_key} section ('Attempt any {sec_rule.get('attempt_count')}') "
                            "cannot have unequal per-question marks without an explicit marking rule."
                        )
                    if len(distinct_marks) == 1:
                        m_each = next(iter(distinct_marks))
                        sec_rule["marks_each"] = m_each
                        snap[default_key] = m_each
                        sec_rule["section_marks"] = int(sec_rule.get("attempt_count", len(items))) * m_each
                else:
                    if len(distinct_marks) == 1:
                        sec_rule["marks_each"] = next(iter(distinct_marks))
                    sec_rule["section_marks"] = sum(int(it["marks"]) for it in items)

        snap = normalize_snapshot(snap)
        next_rev = expected_revision + 1
        db().execute(
            "INSERT INTO paper_revisions("
            "paper_document_id, revision_no, snapshot_json, edited_by_user_id, change_summary, created_at"
            ") VALUES (?, ?, ?, ?, ?, ?)",
            (doc_row["id"], next_rev, json.dumps(snap, ensure_ascii=False),
             user["id"], str(change_summary)[:200], db().ts(now_dt)),
        )
        db().execute(
            "UPDATE paper_documents SET current_revision=?, title=?, total_marks=?, updated_at=? WHERE id=?",
            (next_rev, snap["title"][:160], snap["marks"], db().ts(now_dt), doc_row["id"]),
        )
        new_doc = db().execute("SELECT * FROM paper_documents WHERE id=?", (doc_row["id"],)).fetchone()
        new_rev = db().execute(
            "SELECT * FROM paper_revisions WHERE paper_document_id=? AND revision_no=?",
            (doc_row["id"], next_rev),
        ).fetchone()
    return _hydrate_doc(new_doc, new_rev)


def reorder_draft_question(
    public_id: str, *, user, expected_revision: int, kind: str, index: int, direction: str
) -> dict:
    """Move a single question up or down by one position (0 credits)."""
    if kind not in ("mcq", "short", "long"):
        raise ValueError("Invalid question section.")
    if direction not in ("up", "down"):
        raise ValueError("Direction must be 'up' or 'down'.")
    doc = get_paper_document(public_id, user=user, require_edit=True)
    snap = doc["paper"]
    list_key = {"mcq": "mcqs", "short": "short_items", "long": "long_items"}[kind]
    order_key = {"mcq": "mcq_order", "short": "short_order", "long": "long_order"}[kind]
    total = len(snap[list_key])
    if not 0 <= index < total:
        raise ValueError("Question index out of range.")
    swap_with = index - 1 if direction == "up" else index + 1
    if not 0 <= swap_with < total:
        return doc
    perm = list(range(total))
    perm[index], perm[swap_with] = perm[swap_with], perm[index]
    return update_draft_document(
        public_id,
        user=user,
        expected_revision=expected_revision,
        updates={order_key: perm},
        change_summary=f"Reordered {kind} question #{index + 1} {direction}",
    )


def reviewed_alternatives(doc, snap, kind):
    """Filter again at replacement time so stale choices cannot bypass review."""
    from .questions_bank import query_reviewed_pool

    key = {"mcq": "mcqs", "short": "short_items", "long": "long_items"}.get(kind)
    if not key or not snap[key] or snap.get("generation_mode") != "reviewed_only":
        raise ValueError("Choose a question section from a reviewed draft.")
    existing = {item["text"] for item in snap[key]}
    pool = query_reviewed_pool(
        level=snap["cls"], subject=snap["subject"], chapters=snap.get("chapters") or [snap["subject"]],
        medium=snap.get("medium") or "English Medium",
        edition=snap.get("edition") or snap.get("textbook_edition") or "",
        institute_id=doc["institute_id"],
    )
    return [q for q in pool.get(kind, []) if q["prompt_text"] not in existing]


def replace_draft_question(
    public_id: str, *, user, expected_revision: int, kind: str, index: int,
    question_id: int | None = None,
) -> dict:
    """Replace one question inside an existing draft (0 credits, abuse-resistant rate limits)."""
    if kind not in ("mcq", "short", "long"):
        raise ValueError("Question kind must be mcq, short, or long.")
    if not isinstance(expected_revision, int) or expected_revision < 1:
        raise ValueError("expected_revision must be a positive integer.")

    if not _check_rate_limit("q-replace-hr", str(user["id"]), limit=REPLACE_HOURLY_LIMIT, window_seconds=3600):
        raise ReplacementRateLimitError(
            f"Question replacement rate limit reached ({REPLACE_HOURLY_LIMIT}/hour). Please wait before replacing more questions."
        )

    now_dt = utc_now()
    with db().transaction():
        doc_row = db().execute("SELECT * FROM paper_documents WHERE public_id=?", (public_id,)).fetchone()
        if doc_row is None:
            raise KeyError(public_id)
        db().lock(f"paper:{doc_row['id']}")
        doc_row = db().execute("SELECT * FROM paper_documents WHERE id=?", (doc_row["id"],)).fetchone()
        _can_access_doc(doc_row, user, require_edit=True)
        if doc_row["status"] != "draft":
            raise FinalizedPaperError("Finalized papers cannot be edited.")
        if doc_row["current_revision"] != expected_revision:
            raise RevisionConflictError(
                f"Paper was updated elsewhere (expected revision {expected_revision}, "
                f"current revision is {doc_row['current_revision']})."
            )
        if doc_row["replace_count"] >= MAX_DRAFT_REPLACEMENTS:
            raise ReplacementRateLimitError(
                f"This draft has reached the maximum of {MAX_DRAFT_REPLACEMENTS} individual question replacements. "
                "Generate a new paper if you need a completely different set."
            )

        rev_row = db().execute(
            "SELECT * FROM paper_revisions WHERE paper_document_id=? AND revision_no=?",
            (doc_row["id"], expected_revision),
        ).fetchone()
        snap = normalize_snapshot(json.loads(rev_row["snapshot_json"]))
        level = snap["cls"]
        subject = snap["subject"]
        chapters = snap.get("chapters") or [subject]

        list_key = {"mcq": "mcqs", "short": "short_items", "long": "long_items"}[kind]
        if not 0 <= index < len(snap[list_key]):
            raise ValueError("Question index out of range.")

        # Build candidate pool excluding current items.
        existing_texts = {
            (q["text"] if isinstance(q, dict) else str(q)) for q in snap[list_key]
        }
        old_item = snap[list_key][index]
        if question_id is not None and (type(question_id) is not int or snap.get("generation_mode") != "reviewed_only"):
            raise ValueError("Select a valid reviewed question.")

        if current_app.config.get('CURRENT_TEXTBOOKS_ONLY') and snap.get('generation_mode') != 'reviewed_only':
            raise ValueError('Create a new paper from current reviewed textbooks before replacing questions. Existing papers can still be edited and downloaded.')

        if snap.get("generation_mode") == "reviewed_only":
            candidates = reviewed_alternatives(doc_row, snap, kind)
            if question_id is not None:
                candidates = [q for q in candidates if q["id"] == question_id]
            if not candidates:
                raise ValueError(
                    "No alternate reviewed question is available for the selected chapters, medium, and edition."
                )
            picked = shuffled(candidates)[0]
            if kind == "mcq":
                opts = shuffled(picked["options"])
                snap["mcqs"][index] = {
                    "id": f"mcq-{index + 1}-{secrets.token_hex(4)}",
                    "text": picked["prompt_text"],
                    "options": opts,
                    "answer": picked["correct_answer"],
                    "marks": old_item["marks"],
                    "source_id": f"q:{picked['id']}",
                    "provenance": "reviewed_bank",
                    "chapter": picked.get("chapter", ""),
                    "textbook_edition": picked["textbook_edition"],
                    "source_book_id": picked["source_book_id"],
                    "source_page_ref": picked["source_page_ref"],
                    "modified": False,
                    "verified": True,
                }
            else:
                snap[list_key][index] = {
                    "id": f"{kind}-{index + 1}-{secrets.token_hex(4)}",
                    "text": picked["prompt_text"],
                    "marks": old_item["marks"],
                    "source_id": f"q:{picked['id']}",
                    "provenance": "reviewed_bank",
                    "chapter": picked.get("chapter", ""),
                    "textbook_edition": picked["textbook_edition"],
                    "source_book_id": picked["source_book_id"],
                    "source_page_ref": picked["source_page_ref"],
                    "modified": False,
                    "verified": True,
                }
        else:
            pool = {"mcq": [], "short": [], "long": []}
            seen_m = set(existing_texts) if kind == "mcq" else set()
            seen_s = set(existing_texts) if kind == "short" else set()
            seen_l = set(existing_texts) if kind == "long" else set()
            for ch in chapters:
                bank = get_questions(subject, ch, level)
                if kind == "mcq":
                    for q in bank["mcq"]:
                        if q[0] not in seen_m:
                            seen_m.add(q[0])
                            pool["mcq"].append(q)
                elif kind == "short":
                    for q in bank["short"]:
                        if q not in seen_s:
                            seen_s.add(q)
                            pool["short"].append(q)
                else:
                    for q in bank["long"]:
                        if q not in seen_l:
                            seen_l.add(q)
                            pool["long"].append(q)

            if not pool[kind]:
                want = {"mcq": 1 if kind == "mcq" else 0, "short": 1 if kind == "short" else 0, "long": 1 if kind == "long" else 0}
                fill_pool(pool, seen_m, seen_s, seen_l, subject, level, want, chapters)

            if not pool[kind]:
                raise ValueError("No alternate replacement question is available for this section.")

            picked = shuffled(pool[kind])[0]
            if kind == "mcq":
                opts = shuffled(picked[1])
                snap["mcqs"][index] = {
                    "id": f"mcq-{index + 1}-{secrets.token_hex(4)}",
                    "text": picked[0],
                    "options": opts,
                    "answer": picked[2],
                    "marks": old_item["marks"],
                    "source_id": _source_fingerprint("mcq", level, subject, picked[0]),
                    "provenance": "bank_replacement",
                    "modified": False,
                    "verified": False,
                }
            else:
                snap[list_key][index] = {
                    "id": f"{kind}-{index + 1}-{secrets.token_hex(4)}",
                    "text": picked,
                    "marks": old_item["marks"],
                    "source_id": _source_fingerprint(kind, level, subject, picked),
                    "provenance": "bank_replacement",
                    "modified": False,
                    "verified": False,
                }

        snap = normalize_snapshot(snap)
        next_rev = expected_revision + 1
        db().execute(
            "INSERT INTO paper_revisions("
            "paper_document_id, revision_no, snapshot_json, edited_by_user_id, change_summary, created_at"
            ") VALUES (?, ?, ?, ?, ?, ?)",
            (doc_row["id"], next_rev, json.dumps(snap, ensure_ascii=False),
             user["id"], f"Replaced {kind} question #{index + 1}", db().ts(now_dt)),
        )
        db().execute(
            "UPDATE paper_documents SET current_revision=?, replace_count=replace_count+1, "
            "total_marks=?, updated_at=? WHERE id=?",
            (next_rev, snap["marks"], db().ts(now_dt), doc_row["id"]),
        )
        new_doc = db().execute("SELECT * FROM paper_documents WHERE id=?", (doc_row["id"],)).fetchone()
        new_rev = db().execute(
            "SELECT * FROM paper_revisions WHERE paper_document_id=? AND revision_no=?",
            (doc_row["id"], next_rev),
        ).fetchone()
    return _hydrate_doc(new_doc, new_rev)


def finalize_paper_document(public_id: str, *, user, expected_revision: int) -> dict:
    """Lock a draft paper into an immutable finalized snapshot (0 credits)."""
    if not isinstance(expected_revision, int) or expected_revision < 1:
        raise ValueError("expected_revision must be a positive integer.")
    now_dt = utc_now()
    with db().transaction():
        doc_row = db().execute("SELECT * FROM paper_documents WHERE public_id=?", (public_id,)).fetchone()
        if doc_row is None:
            raise KeyError(public_id)
        db().lock(f"paper:{doc_row['id']}")
        doc_row = db().execute("SELECT * FROM paper_documents WHERE id=?", (doc_row["id"],)).fetchone()
        _can_access_doc(doc_row, user, require_edit=True)
        if doc_row["status"] == "finalized":
            raise FinalizedPaperError("Paper is already finalized.")
        if doc_row["current_revision"] != expected_revision:
            raise RevisionConflictError(
                f"Paper was updated elsewhere (expected revision {expected_revision}, "
                f"current revision is {doc_row['current_revision']})."
            )
        db().execute(
            "UPDATE paper_documents SET status='finalized', finalized_at=?, updated_at=? WHERE id=?",
            (db().ts(now_dt), db().ts(now_dt), doc_row["id"]),
        )
        record_audit_event(
            action="paper.finalized",
            target_type="paper_document",
            target_id=doc_row["id"],
            actor_user_id=user["id"],
            institute_id=doc_row["institute_id"],
            metadata={"public_id": public_id, "revision": expected_revision},
            connection=db(),
        )
        new_doc = db().execute("SELECT * FROM paper_documents WHERE id=?", (doc_row["id"],)).fetchone()
        rev_row = db().execute(
            "SELECT * FROM paper_revisions WHERE paper_document_id=? AND revision_no=?",
            (doc_row["id"], expected_revision),
        ).fetchone()
    return _hydrate_doc(new_doc, rev_row)


def delete_paper_document(public_id: str, *, user) -> dict:
    with db().transaction():
        doc_row = db().execute("SELECT * FROM paper_documents WHERE public_id=?", (public_id,)).fetchone()
        if doc_row is None:
            raise KeyError(public_id)
        _can_access_doc(doc_row, user, require_edit=True)
        db().execute("DELETE FROM paper_documents WHERE id=?", (doc_row["id"],))
    return {"public_id": public_id, "title": doc_row["title"]}

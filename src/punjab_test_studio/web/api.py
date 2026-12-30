"""JSON API (v1) — the programmatic surface of the Studio."""

import json
import secrets

from flask import Blueprint, Response, current_app, g, jsonify, make_response, request

from ..core import (boards_for, chapters_of, key_text,
                    level_label, paper_text, subjects_of)
from ..core.constants import LEVEL_LABELS, LEVEL_ORDER, PRESETS

from .auth import _check_rate_limit, _session_digest, db, delete_saved, read_saved, save_test
from .billing import (
    DuplicateGenerationError,
    QuotaExceededError,
    commit_generation_credit,
    get_entitlement_status,
    release_generation_credit,
    reserve_generation_credit,
)
from .database import CURRENT_SCHEMA_VERSION
from .branding import get_branding_profile, resolve_paper_branding_snapshot, save_branding_profile
from .drive_sync import list_library_books
from .institutes import get_active_membership, resolve_requested_institute_id
from .patterns import create_pattern, delete_pattern, get_pattern, list_patterns
from .questions_bank import ReviewedShortageError, query_reviewed_pool
from .versions import generate_paper_set, get_paper_set_by_public_id
from .papers import (
    FinalizedPaperError,
    ReplacementRateLimitError,
    RevisionConflictError,
    delete_paper_document,
    finalize_paper_document,
    get_paper_document,
    list_document_revisions,
    list_workspace_documents,
    replace_draft_question,
    reviewed_alternatives,
    update_draft_document,
)

api_bp = Blueprint("api", __name__)

MAX_COUNTS = {"mcq_count": 100, "short_count": 100, "long_count": 40}


def _saved_path():
    return current_app.config.get("SAVED_TESTS_PATH")


def _error(message, status=400):
    return jsonify({"error": message}), status


def _serialize_entitlement(ent: dict) -> dict:
    return {
        "mode": ent["mode"],
        "plan_code": ent["plan_code"],
        "plan_name": ent["plan_name"],
        "unlimited": ent["unlimited"],
        "free_limit": ent["free_limit"],
        "free_used": ent["free_used"],
        "free_remaining": ent["free_remaining"],
        "cycle_end_display": ent["cycle_end_display"],
        "expires_display": ent["expires_display"],
        "remaining_days": ent["remaining_days"],
        "has_custom_branding": ent["has_custom_branding"],
        "expired_notice": ent["expired_notice"],
    }


@api_bp.get("/health")
def health():
    from .. import __version__
    try:
        row = db().execute(
            'SELECT MAX(version) AS version FROM schema_version'
        ).fetchone()
        if row is None or not row['version'] or row['version'] < CURRENT_SCHEMA_VERSION:
            return jsonify(status='unavailable'), 503
    except Exception:
        return jsonify(status='unavailable'), 503
    return jsonify({"status": "ok", "service": "punjab-test-studio",
                    "version": __version__, "schema_version": row['version']})


@api_bp.get("/levels")
def levels():
    return jsonify({"levels": [
        {"id": level, "label": LEVEL_LABELS[level],
         "boards": boards_for(level)} for level in LEVEL_ORDER]})


@api_bp.get("/subjects")
def subjects():
    level = request.args.get("level", "")
    if level not in LEVEL_LABELS:
        return _error("Unknown level: %r" % level)
    return jsonify({"level": level, "label": level_label(level),
                    "subjects": subjects_of(level)})


@api_bp.get("/chapters")
def chapters():
    level = request.args.get("level", "")
    subject = request.args.get("subject", "")
    try:
        items = chapters_of(level, subject)
    except Exception:
        return _error("Unknown level or subject.")
    return jsonify({"level": level, "subject": subject,
                    "chapters": items})


@api_bp.get("/question-availability")
def question_availability():
    """Counts only, scoped to the signed-in workspace. Never reserve credits here."""
    level = request.args.get("level", "")
    subject = request.args.get("subject", "")
    medium = request.args.get("medium", "English Medium")
    edition = request.args.get("edition", "").strip()
    if (level not in LEVEL_ORDER or subject not in subjects_of(level)
            or medium not in ("English Medium", "Urdu Medium", "Bilingual") or len(edition) > 120):
        return _error("Check the class, subject, medium and edition.")
    chapters = chapters_of(level, subject)
    counts = {chapter: dict(mcq=0, short=0, long=0) for chapter in chapters}
    try:
        pool = query_reviewed_pool(level=level, subject=subject, medium=medium, edition=edition,
                                   chapters=chapters, institute_id=resolve_requested_institute_id(None))
    except ValueError as exc:
        return _error(str(exc))
    for kind, rows in pool.items():
        for row in rows:
            if row["chapter"] in counts:
                counts[row["chapter"]][kind] += 1
    response = jsonify(chapters=counts)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@api_bp.get("/presets")
def presets():
    return jsonify({"presets": {
        name: {"mcq_count": counts[0], "short_count": counts[1],
               "long_count": counts[2]}
        for name, counts in PRESETS.items()}})


@api_bp.get("/library/books")
def api_published_library_books():
    return jsonify({"books": list_library_books(include_unpublished=False)})


@api_bp.get("/me")
def me():
    inst = (getattr(g, "workspace", None) or {}).get("institute")
    inst_id = inst["institute_id"] if inst else None
    ent = get_entitlement_status(g.user, institute_id=inst_id)
    return jsonify({
        "user": {
            "id": g.user["id"],
            "name": g.user["name"],
            "email": g.user["email"],
            "platform_role": g.user["platform_role"],
            "status": g.user["status"],
            "email_verified": g.user["email_verified_at"] is not None,
        },
        "reviewed_only": bool(current_app.config.get("CURRENT_TEXTBOOKS_ONLY")),
        "workspace": g.workspace,
        "memberships": g.memberships,
        "entitlement": _serialize_entitlement(ent),
    })


@api_bp.post("/workspace/switch")
def api_switch_workspace():
    body = request.get_json(silent=True) or {}
    inst_raw = body.get("institute_id")
    if inst_raw in (None, "", "personal"):
        with db().transaction():
            db().execute("UPDATE sessions SET active_institute_id=NULL WHERE digest=?", (_session_digest(),))
        return jsonify({"workspace": {"mode": "personal", "institute": None, "role": None}})
    try:
        inst_id = int(inst_raw)
    except (TypeError, ValueError):
        return _error("Invalid institute_id.", 400)
    membership = get_active_membership(g.user["id"], inst_id)
    if membership is None:
        return _error("You do not have active access to that institute.", 403)
    with db().transaction():
        db().execute("UPDATE sessions SET active_institute_id=? WHERE digest=?", (inst_id, _session_digest()))
    return jsonify({"workspace": {"mode": "institute", "institute": membership, "role": membership["role"]}})


def _int_field(body, name, default):
    try:
        raw = body.get(name, default)
        if isinstance(raw, bool) or isinstance(raw, float):
            raise ValueError()
        value = int(raw)
    except (TypeError, ValueError):
        raise ValueError("%s must be a whole number." % name)
    cap = MAX_COUNTS.get(name)
    if value < 0 or (cap is not None and value > cap):
        raise ValueError("%s must be between 0 and %s."
                         % (name, cap if cap is not None else value))
    return value


@api_bp.post("/papers")
def create_paper():
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return _error("Request body must be a JSON object.")
    for flag in ("show_marking_table", "use_alternate_questions"):
        if flag in body and type(body[flag]) is not bool:
            return _error(flag + " must be a boolean.")
    if "pattern_id" in body and body["pattern_id"] is not None:
        if type(body["pattern_id"]) is not int or body["pattern_id"] < 1:
            return _error("pattern_id must be a positive integer.")
    if "idempotency_key" in body and not isinstance(body["idempotency_key"], str):
        return _error("idempotency_key must be text.")
    inst_id = resolve_requested_institute_id(body.get("institute_id"))
    if not _check_rate_limit("gen-rate", str(g.user["id"]), limit=60, window_seconds=3600):
        return _error("Generation rate limit reached. Please wait before creating more papers.", 429)

    try:
        version_count = _int_field(body, "version_count", 1)
    except ValueError as exc:
        return _error(str(exc))
    if not 1 <= version_count <= 3:
        return _error("version_count must be 1, 2, or 3.")

    idem_key = (
        (request.headers.get("Idempotency-Key") or body.get("idempotency_key") or "").strip()
        or secrets.token_urlsafe(24)
    )
    try:
        reservation = reserve_generation_credit(
            g.user,
            idempotency_key=idem_key,
            requested_credits=version_count,
            institute_id=inst_id,
        )
    except QuotaExceededError as exc:
        return jsonify({"error": str(exc), "entitlement": _serialize_entitlement(exc.entitlement)}), 402
    except DuplicateGenerationError as exc:
        return _error(str(exc), 409)

    if reservation["replayed"]:
        payload = json.loads(reservation["result_json"]) if reservation["result_json"] else {}
        resp = make_response(jsonify(payload), 200)
        resp.headers["X-Idempotent-Replay"] = "1"
        return resp

    req_id = reservation["request_id"]
    generation_mode = str(body.get("generation_mode") or ("reviewed_only" if current_app.config.get("CURRENT_TEXTBOOKS_ONLY") else "legacy_practice")).strip()
    edition = str(body.get("edition") or "").strip()
    exam_year = str(body.get("exam_year") or "").strip()
    use_alt = bool(body.get("use_alternate_questions", False))
    try:
        pattern_id = body.get("pattern_id")
        if pattern_id is not None:
            pat = get_pattern(int(pattern_id), user=g.user)
            level = pat["level"]
            subject = pat["subject"]
            pattern_def = pat["definition"]
            board = body.get("board") or pat["board"] or None
            medium = body.get("medium") or pat["medium"] or "English Medium"
            time_allowed = _int_field(body, "time_allowed", pat["time_allowed"])
            passing = _int_field(body, "passing", pat["passing_percent"])
            exam_year = exam_year or pat.get("exam_year", "")
            pattern_id = pat["id"]
        elif isinstance(body.get("sections"), list):
            level = str(body.get("level", "9"))
            subject = str(body.get("subject", "Mathematics"))
            pattern_def = {"sections": body["sections"]}
            board = str(body["board"]) if body.get("board") else None
            medium = str(body["medium"]) if body.get("medium") else "English Medium"
            time_allowed = _int_field(body, "time_allowed", 90)
            passing = _int_field(body, "passing", 40)
            pattern_id = None
        else:
            level = str(body.get("level", "9"))
            subject = str(body.get("subject", "Mathematics"))
            mcq_c = _int_field(body, "mcq_count", 10)
            short_c = _int_field(body, "short_count", 10)
            long_c = _int_field(body, "long_count", 3)
            attempt_s = _int_field(body, "attempt_short", short_c) if body.get("attempt_short") is not None else short_c
            attempt_l = _int_field(body, "attempt_long", long_c) if body.get("attempt_long") is not None else long_c
            sections = []
            if mcq_c > 0:
                sections.append({"kind": "mcq", "print_count": mcq_c, "attempt_count": mcq_c,
                                 "marks_each": _int_field(body, "mcq_marks", 1)})
            if short_c > 0:
                sections.append({"kind": "short", "print_count": short_c, "attempt_count": attempt_s,
                                 "marks_each": _int_field(body, "short_marks", 2)})
            if long_c > 0:
                sections.append({"kind": "long", "print_count": long_c, "attempt_count": attempt_l,
                                 "marks_each": _int_field(body, "long_marks", 5)})
            pattern_def = {"sections": sections}
            board = str(body["board"]) if body.get("board") else None
            medium = str(body["medium"]) if body.get("medium") else "English Medium"
            time_allowed = _int_field(body, "time_allowed", 90)
            passing = _int_field(body, "passing", 40)
            pattern_id = None

        school = str(body["school"]) if body.get("school") else "ITONIX Test Studio"
        title = str(body["title"]) if body.get("title") else "Chapter Wise Assessment"
        if len(school) > 160 or len(title) > 160:
            raise ValueError("school and title must be at most 160 characters.")
        if not 1 <= time_allowed <= 600:
            raise ValueError("time_allowed must be between 1 and 600.")
        if not 1 <= passing <= 100:
            raise ValueError("passing must be between 1 and 100.")
        chapters_arg = body.get("chapters")
        if chapters_arg is not None and (not isinstance(chapters_arg, list) or any(not isinstance(c, str) for c in chapters_arg)):
            raise ValueError("chapters must be a list of chapter names.")

        paper_set = generate_paper_set(
            user=g.user,
            level=level,
            subject=subject,
            chapters=chapters_arg,
            pattern_def=pattern_def,
            version_count=version_count,
            generation_mode=generation_mode,
            use_alternate_questions=use_alt,
            school=school,
            title=title,
            board=board,
            medium=medium,
            edition=edition,
            exam_year=exam_year,
            time_allowed=time_allowed,
            passing=passing,
            institute_id=inst_id,
            pattern_id=pattern_id,
            show_marking_table=bool(body.get("show_marking_table", False)),
            branding=resolve_paper_branding_snapshot(g.user, institute_id=inst_id),
        )
    except KeyError:
        release_generation_credit(req_id, error_message="Pattern not found")
        return _error("Pattern not found.", 404)
    except ReviewedShortageError as exc:
        release_generation_credit(req_id, error_message=str(exc))
        return jsonify({"error": str(exc), "shortages": exc.shortages}), 422
    except ValueError as exc:
        release_generation_credit(req_id, error_message=str(exc))
        return _error(str(exc))
    except Exception as exc:
        release_generation_credit(req_id, error_message=str(exc))
        raise

    doc = paper_set["documents"][0]
    snap = doc["paper"]
    versions_out = [
        {
            "document_id": d["id"],
            "public_id": d["public_id"],
            "version_label": d["version_label"],
            "status": d["status"],
            "revision": d["revision"],
            "paper": d["paper"],
            "paper_text": paper_text(d["paper"]),
            "answer_key": key_text(d["paper"]),
        }
        for d in paper_set["documents"]
    ]
    response_payload = {
        "set_public_id": paper_set["set_public_id"],
        "version_count": paper_set["version_count"],
        "document_id": doc["id"],
        "public_id": doc["public_id"],
        "status": doc["status"],
        "revision": doc["revision"],
        "paper": snap,
        "paper_text": paper_text(snap),
        "answer_key": key_text(snap),
        "versions": versions_out,
    }
    commit_generation_credit(req_id, result_token=doc["public_id"], result_json=json.dumps(response_payload))
    return jsonify(response_payload)


# ----------------------------------------- Paper Patterns & Sets API

@api_bp.get("/patterns")
def api_patterns_list():
    inst_param = request.args.get("institute_id")
    inst_id = resolve_requested_institute_id(inst_param) if inst_param not in (None, "") else (
        ((getattr(g, "workspace", None) or {}).get("institute") or {}).get("institute_id")
    )
    try:
        items = list_patterns(user=g.user, institute_id=inst_id)
    except PermissionError as exc:
        return _error(str(exc), 403)
    return jsonify({"patterns": items})


@api_bp.post("/patterns")
def api_patterns_create():
    body = request.get_json(silent=True) or {}
    inst_id = resolve_requested_institute_id(body.get("institute_id"))
    try:
        pat = create_pattern(body, user=g.user, institute_id=inst_id)
    except PermissionError as exc:
        return _error(str(exc), 403)
    except ValueError as exc:
        return _error(str(exc), 400)
    return jsonify({"pattern": pat}), 201


@api_bp.delete("/patterns/<int:pattern_id>")
def api_patterns_delete(pattern_id):
    try:
        removed = delete_pattern(pattern_id, user=g.user)
    except KeyError:
        return _error("Pattern not found.", 404)
    except PermissionError as exc:
        return _error(str(exc), 403)
    return jsonify({"removed": removed})


@api_bp.get("/sets/<set_public_id>")
def api_paper_set_get(set_public_id):
    try:
        data = get_paper_set_by_public_id(set_public_id, user=g.user)
    except KeyError:
        return _error("Paper set not found.", 404)
    return jsonify({"paper_set": data})


@api_bp.get("/branding")
def api_branding_get():
    inst_param = request.args.get("institute_id")
    inst_id = resolve_requested_institute_id(inst_param) if inst_param not in (None, "") else (
        ((getattr(g, "workspace", None) or {}).get("institute") or {}).get("institute_id")
    )
    profile = get_branding_profile(
        user_id=(None if inst_id else g.user["id"]),
        institute_id=inst_id,
    )
    return jsonify({"branding": profile})


@api_bp.post("/branding")
def api_branding_save():
    if request.is_json:
        payload = request.get_json(silent=True) or {}
        logo_bytes = None
        inst_raw = payload.get("institute_id")
    else:
        payload = dict(request.form)
        upload = request.files.get("logo")
        logo_bytes = upload.read() if (upload and upload.filename) else None
        inst_raw = request.form.get("institute_id")
    inst_id = resolve_requested_institute_id(inst_raw) if inst_raw not in (None, "") else (
        ((getattr(g, "workspace", None) or {}).get("institute") or {}).get("institute_id")
    )
    try:
        saved = save_branding_profile(user=g.user, payload=payload, logo_bytes=logo_bytes, institute_id=inst_id)
    except PermissionError as exc:
        return _error(str(exc), 403)
    except ValueError as exc:
        return _error(str(exc), 400)
    return jsonify({"branding": saved})


# ----------------------------------------- Persistent Documents & Editing API

@api_bp.get("/documents")
def documents_list():
    inst_param = request.args.get("institute_id")
    inst_id = resolve_requested_institute_id(inst_param) if inst_param not in (None, "") else (
        ((getattr(g, "workspace", None) or {}).get("institute") or {}).get("institute_id")
    )
    try:
        docs = list_workspace_documents(g.user, institute_id=inst_id)
    except PermissionError as exc:
        return _error(str(exc), 403)
    return jsonify({"documents": docs})


@api_bp.get("/documents/<public_id>")
def document_get(public_id):
    try:
        doc = get_paper_document(public_id, user=g.user)
    except KeyError:
        return _error("Paper document not found.", 404)
    snap = doc["paper"]
    return jsonify({
        "document": {k: v for k, v in doc.items() if k != "paper"},
        "paper": snap,
        "paper_text": paper_text(snap),
        "answer_key": key_text(snap),
    })


@api_bp.get("/documents/<public_id>/paper.pdf")
def document_pdf(public_id):
    from .pdf_export import paper_pdf

    try:
        doc = get_paper_document(public_id, user=g.user)
    except KeyError:
        return _error("Paper document not found.", 404)
    return Response(paper_pdf(doc["paper"]), mimetype="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="paper.pdf"',
    })


@api_bp.patch("/documents/<public_id>")
def document_patch(public_id):
    body = request.get_json(silent=True) or {}
    expected_rev = body.get("expected_revision")
    if isinstance(expected_rev, bool) or not isinstance(expected_rev, int):
        return _error("expected_revision integer is required for optimistic concurrency.", 400)
    try:
        doc = update_draft_document(
            public_id,
            user=g.user,
            expected_revision=expected_rev,
            updates=body.get("updates") if isinstance(body.get("updates"), dict) else body,
            change_summary=str(body.get("change_summary") or "API draft edit"),
        )
    except KeyError:
        return _error("Paper document not found.", 404)
    except PermissionError as exc:
        return _error(str(exc), 403)
    except RevisionConflictError as exc:
        return _error(str(exc), 409)
    except (FinalizedPaperError, ValueError) as exc:
        return _error(str(exc), 400)
    snap = doc["paper"]
    return jsonify({
        "document": {k: v for k, v in doc.items() if k != "paper"},
        "paper": snap,
        "paper_text": paper_text(snap),
        "answer_key": key_text(snap),
    })


@api_bp.get("/documents/<public_id>/alternatives")
def alternatives(public_id):
    try:
        doc = get_paper_document(public_id, user=g.user, require_edit=True)
        if doc["status"] != "draft" or not doc["replacements_remaining"]:
            return _error("No replacements available.")
        rows = reviewed_alternatives(doc, doc["paper"], request.args.get("kind"))
    except KeyError:
        return _error("Paper document not found.", 404)
    except PermissionError as exc:
        return _error(str(exc), 403)
    except ValueError as exc:
        return _error(str(exc))
    return jsonify(choices=[{"id": q["id"], "text": q["prompt_text"]} for q in rows[:20]])


@api_bp.post("/documents/<public_id>/replace")
def document_replace_question(public_id):
    body = request.get_json(silent=True) or {}
    expected_rev = body.get("expected_revision")
    index = body.get("index")
    if isinstance(expected_rev, bool) or not isinstance(expected_rev, int):
        return _error("expected_revision integer is required.", 400)
    if isinstance(index, bool) or not isinstance(index, int):
        return _error("index integer is required.", 400)
    try:
        doc = replace_draft_question(
            public_id,
            user=g.user,
            expected_revision=expected_rev,
            kind=str(body.get("kind") or ""),
            index=index,
            question_id=body.get("question_id"),
        )
    except KeyError:
        return _error("Paper document not found.", 404)
    except PermissionError as exc:
        return _error(str(exc), 403)
    except RevisionConflictError as exc:
        return _error(str(exc), 409)
    except ReplacementRateLimitError as exc:
        return _error(str(exc), 429)
    except (FinalizedPaperError, ValueError) as exc:
        return _error(str(exc), 400)
    snap = doc["paper"]
    return jsonify({
        "document": {k: v for k, v in doc.items() if k != "paper"},
        "paper": snap,
        "answer_key": key_text(snap),
    })


@api_bp.post("/documents/<public_id>/finalize")
def document_finalize(public_id):
    body = request.get_json(silent=True) or {}
    expected_rev = body.get("expected_revision")
    if isinstance(expected_rev, bool) or not isinstance(expected_rev, int):
        return _error("expected_revision integer is required.", 400)
    try:
        doc = finalize_paper_document(public_id, user=g.user, expected_revision=expected_rev)
    except KeyError:
        return _error("Paper document not found.", 404)
    except PermissionError as exc:
        return _error(str(exc), 403)
    except RevisionConflictError as exc:
        return _error(str(exc), 409)
    except (FinalizedPaperError, ValueError) as exc:
        return _error(str(exc), 400)
    return jsonify({"document": {k: v for k, v in doc.items() if k != "paper"}})


@api_bp.get("/documents/<public_id>/revisions")
def document_revisions(public_id):
    try:
        revs = list_document_revisions(public_id, user=g.user)
    except KeyError:
        return _error("Paper document not found.", 404)
    return jsonify({"revisions": revs})


@api_bp.delete("/documents/<public_id>")
def document_delete(public_id):
    try:
        removed = delete_paper_document(public_id, user=g.user)
    except KeyError:
        return _error("Paper document not found.", 404)
    except PermissionError as exc:
        return _error(str(exc), 403)
    return jsonify({"removed": removed})


# ------------------------------------------------------- Legacy Saved Library

@api_bp.get("/saved")
def saved_list():
    inst_param = request.args.get("institute_id")
    if inst_param not in (None, ""):
        inst_id = resolve_requested_institute_id(inst_param)
        return jsonify({"saved": read_saved(_saved_path(), institute_id=inst_id)})
    return jsonify({"saved": read_saved(_saved_path())})


@api_bp.post("/saved")
def saved_add():
    body = request.get_json(silent=True) or {}
    inst_id = "__active__"
    if "institute_id" in body and body.get("institute_id") not in (None, ""):
        inst_id = resolve_requested_institute_id(body.get("institute_id"))
    paper = body.get("paper") or body
    if not isinstance(paper, dict) or "subject" not in paper:
        return _error("Body must be a generated paper object.")
    text_fields = ('cls', 'clsLabel', 'title', 'school', 'subject', 'board', 'medium')
    number_fields = ('marks', 'time', 'passing', 'mcqMarks', 'shortMarks', 'longMarks')
    if any(not isinstance(paper.get(k), str) or len(paper[k]) > 160 for k in text_fields):
        return _error("Paper metadata must be text of at most 160 characters.")
    if any(type(paper.get(k)) is not int or not 0 <= paper[k] <= 20000 for k in number_fields):
        return _error("Paper marks and time must be valid integers.")
    if any(not isinstance(paper.get(k), list) or len(paper[k]) > 100 for k in ('mcqs', 'shorts', 'longs', 'chapters')):
        return _error("Paper sections must be lists with at most 100 entries.")
    if any(not isinstance(q, str) or len(q) > 4000 for k in ('shorts', 'longs', 'chapters') for q in paper[k]):
        return _error("Question text is invalid.")
    for q in paper['mcqs']:
        if not isinstance(q, dict) or not isinstance(q.get('text'), str) or len(q['text']) > 4000:
            return _error("MCQ text is invalid.")
        if not isinstance(q.get('options'), list) or len(q['options']) != 4 or any(not isinstance(o, str) or len(o) > 4000 for o in q['options']):
            return _error("An MCQ needs four text options.")
        if q.get('answer') not in q['options']:
            return _error("An MCQ answer must match one option.")
    if not chapters_of(paper['cls'], paper['subject']):
        return _error("Unknown class or subject.")
    clean_paper = {k: paper[k] for k in text_fields}
    for k in number_fields:
        clean_paper[k] = paper[k]
    clean_paper['chapters'] = list(paper['chapters'])
    clean_paper['shorts'] = list(paper['shorts'])
    clean_paper['longs'] = list(paper['longs'])
    clean_paper['mcqs'] = [
        {'text': q['text'], 'options': list(q['options']), 'answer': q['answer']}
        for q in paper['mcqs']
    ]
    if isinstance(paper.get('instructions'), str) and len(paper['instructions']) <= 1000:
        clean_paper['instructions'] = paper['instructions']
    if isinstance(paper.get('show_marking_table'), bool):
        clean_paper['show_marking_table'] = paper['show_marking_table']
    save_test(clean_paper, _saved_path(), institute_id=inst_id)
    return jsonify({"saved": read_saved(_saved_path(), institute_id=inst_id)}), 201


@api_bp.delete("/saved/<int:index>")
def saved_delete(index):
    inst_param = request.args.get("institute_id")
    inst_id = resolve_requested_institute_id(inst_param) if inst_param not in (None, "") else "__active__"
    try:
        removed = delete_saved(index, _saved_path(), institute_id=inst_id)
    except IndexError:
        return _error("No saved test at index %d." % index, 404)
    return jsonify({"removed": removed,
                    "saved": read_saved(_saved_path(), institute_id=inst_id)})

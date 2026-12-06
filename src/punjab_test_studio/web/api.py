"""JSON API (v1) — the programmatic surface of the Studio."""

import json
import secrets

from flask import Blueprint, current_app, g, jsonify, make_response, request

from ..core import (boards_for, chapters_of, generate_paper, key_text,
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
from .institutes import get_active_membership, resolve_requested_institute_id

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


@api_bp.get("/presets")
def presets():
    return jsonify({"presets": {
        name: {"mcq_count": counts[0], "short_count": counts[1],
               "long_count": counts[2]}
        for name, counts in PRESETS.items()}})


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
    inst_id = resolve_requested_institute_id(body.get("institute_id"))
    if not _check_rate_limit("gen-rate", str(g.user["id"]), limit=60, window_seconds=3600):
        return _error("Generation rate limit reached. Please wait before creating more papers.", 429)

    idem_key = (
        (request.headers.get("Idempotency-Key") or body.get("idempotency_key") or "").strip()
        or secrets.token_urlsafe(24)
    )
    try:
        reservation = reserve_generation_credit(
            g.user,
            idempotency_key=idem_key,
            requested_credits=1,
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
    try:
        kwargs = {
            "level": str(body.get("level", "9")),
            "subject": str(body.get("subject", "Mathematics")),
            "chapters": body.get("chapters") or None,
            "mcq_count": _int_field(body, "mcq_count", 10),
            "short_count": _int_field(body, "short_count", 10),
            "long_count": _int_field(body, "long_count", 3),
            "mcq_marks": _int_field(body, "mcq_marks", 1),
            "short_marks": _int_field(body, "short_marks", 2),
            "long_marks": _int_field(body, "long_marks", 5),
        }
        for text_field in ("school", "title", "board", "medium"):
            if body.get(text_field):
                kwargs[text_field] = str(body[text_field])
        for num_field in ("time_allowed", "passing"):
            if body.get(num_field) is not None:
                kwargs[num_field] = _int_field(body, num_field, 0)
        paper = generate_paper(**kwargs)
    except ValueError as exc:
        release_generation_credit(req_id, error_message=str(exc))
        return _error(str(exc))
    except Exception as exc:
        release_generation_credit(req_id, error_message=str(exc))
        raise

    response_payload = {
        "paper": paper,
        "paper_text": paper_text(paper),
        "answer_key": key_text(paper),
    }
    commit_generation_credit(req_id, result_json=json.dumps(response_payload))
    return jsonify(response_payload)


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
    save_test(paper, _saved_path(), institute_id=inst_id)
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

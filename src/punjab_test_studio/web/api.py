"""JSON API (v1) — the programmatic surface of the Studio.

Endpoints
---------
GET    /api/v1/health            service + version
GET    /api/v1/levels            levels, labels and boards
GET    /api/v1/subjects?level=9  subjects of a level
GET    /api/v1/chapters?level=9&subject=Physics
GET    /api/v1/presets           paper presets (mixed / mcq / ...)
POST   /api/v1/papers            generate a paper (JSON body)
GET    /api/v1/saved             saved-tests library
POST   /api/v1/saved             save a paper body to the library
DELETE /api/v1/saved/<index>     remove a saved paper

``POST /papers`` body mirrors :func:`generate_paper`'s parameters;
counts are capped at 100 MCQs / 100 short / 40 long, as in the core.
Errors are JSON: ``{"error": "..."}`` with a 400 status.
"""

from flask import Blueprint, current_app, jsonify, request

from ..core import (boards_for, chapters_of, delete_saved,
                    generate_paper, key_text, level_label, paper_text,
                    read_saved, save_test, subjects_of)
from ..core.constants import LEVEL_LABELS, LEVEL_ORDER, PRESETS

from .auth import read_saved, save_test, delete_saved

api_bp = Blueprint("api", __name__)

MAX_COUNTS = {"mcq_count": 100, "short_count": 100, "long_count": 40}


def _saved_path():
    return current_app.config.get("SAVED_TESTS_PATH")


def _error(message, status=400):
    return jsonify({"error": message}), status


@api_bp.get("/health")
def health():
    from .. import __version__
    from .database import db
    try:
        row = db().execute('SELECT version FROM schema_version WHERE version=1').fetchone()
        if row is None:
            return jsonify(status='unavailable'), 503
    except Exception:
        return jsonify(status='unavailable'), 503
    return jsonify({"status": "ok", "service": "punjab-test-studio",
                    "version": __version__})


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
        return _error(str(exc))
    return jsonify({"paper": paper,
                    "paper_text": paper_text(paper),
                    "answer_key": key_text(paper)})


@api_bp.get("/saved")
def saved_list():
    return jsonify({"saved": read_saved(_saved_path())})


@api_bp.post("/saved")
def saved_add():
    body = request.get_json(silent=True) or {}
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
    if any(not isinstance(q, str) or len(q) > 4000 for k in ('shorts','longs','chapters') for q in paper[k]):
        return _error("Question text is invalid.")
    for q in paper['mcqs']:
        if not isinstance(q, dict) or not isinstance(q.get('text'), str) or len(q['text']) > 4000:
            return _error("MCQ text is invalid.")
        if not isinstance(q.get('options'), list) or len(q['options']) != 4 or any(not isinstance(o,str) or len(o) > 4000 for o in q['options']):
            return _error("An MCQ needs four text options.")
        if q.get('answer') not in q['options']:
            return _error("An MCQ answer must match one option.")
    if not chapters_of(paper['cls'], paper['subject']):
        return _error("Unknown class or subject.")
    save_test(paper, _saved_path())
    return jsonify({"saved": read_saved(_saved_path())}), 201


@api_bp.delete("/saved/<int:index>")
def saved_delete(index):
    try:
        removed = delete_saved(index, _saved_path())
    except IndexError:
        return _error("No saved test at index %d." % index, 404)
    return jsonify({"removed": removed,
                    "saved": read_saved(_saved_path())})

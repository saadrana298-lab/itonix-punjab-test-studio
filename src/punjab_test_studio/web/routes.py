"""HTML routes — the browser interface of the Studio.

Pages
-----
GET  /                        generator form
POST /generate                build a paper, redirect to its page
GET  /paper/<token>           printable paper (+ answer key view)
GET  /paper/<token>/paper.txt download the paper as text
GET  /paper/<token>/key.txt   download the answer key as text
POST /paper/<token>/save      add the paper to the saved library
GET  /saved                   saved-tests library
POST /saved/<index>/delete    remove a saved paper

Paper tokens are *stateless*: the token is the generator settings plus
a random seed, signed with ``SECRET_KEY``. Any server instance can
rebuild the exact same paper from it, so links keep working after a
restart and behind several server processes (e.g. gunicorn workers). A small in-memory cache avoids rebuilding on
every page view. The durable library is the JSON saved-tests file
managed by :mod:`punjab_test_studio.core.storage`.
"""

import random
import threading

from flask import (Blueprint, abort, current_app, redirect,
                   render_template, request, url_for, g)
from itsdangerous import BadSignature, URLSafeTimedSerializer

from ..core import (boards_for, chapters_of, delete_saved, file_slug,
                    generate_paper, key_text, level_label, paper_text,
                    read_saved, save_test, subjects_of)
from ..core.constants import LEVEL_LABELS, LEVEL_ORDER, PRESETS

from .auth import read_saved, save_test, delete_saved, db

web_bp = Blueprint("web", __name__)
_PAPERS = {}
_CACHE_LOCK = threading.Lock()
_MAX_PAPERS = 200          # cache size; papers can always be rebuilt
_SEED_LOCK = threading.Lock()   # generation uses the global ``random``


def _saved_path():
    return current_app.config.get("SAVED_TESTS_PATH")


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"],
                             salt="pts-paper-%s" % g.user["id"])


def _build(params, seed):
    """Generate a paper deterministically from ``params`` + ``seed``."""
    with _SEED_LOCK:
        state = random.getstate()
        random.seed(seed)
        try:
            return generate_paper(**params)
        finally:
            random.setstate(state)


def _cache(token, paper):
    with _CACHE_LOCK:
        _PAPERS[token] = paper
        while len(_PAPERS) > _MAX_PAPERS:
            _PAPERS.pop(next(iter(_PAPERS)))


def _get(token):
    try:
        data = _serializer().loads(token, max_age=7 * 24 * 3600)
        if "saved" in data:
            import json
            row = db().execute("SELECT body FROM papers WHERE id=? AND owner=?", (data["saved"], g.user["id"])).fetchone()
            if row is None:
                abort(404)
            return json.loads(row["body"])
        paper = _PAPERS.get(token)
        if paper is not None:
            return paper
        paper = _build(data["p"], data["s"])
    except (BadSignature, KeyError, TypeError, ValueError):
        abort(404)
    _cache(token, paper)
    return paper


@web_bp.get("/")
def index():
    level = LEVEL_ORDER[0]
    return render_template(
        "index.html", levels=LEVEL_ORDER, labels=LEVEL_LABELS,
        subjects=subjects_of(level), boards=boards_for(level),
        chapters=chapters_of(level, subjects_of(level)[0]),
        presets=PRESETS)


_FIELD_LABELS = {
    "mcq_count": "MCQs", "short_count": "Short questions",
    "long_count": "Long questions", "mcq_marks": "Marks per MCQ",
    "short_marks": "Marks per short", "long_marks": "Marks per long",
    "time_allowed": "Time allowed", "passing": "Passing marks",
}


def _int(form, name, default):
    raw = (form.get(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValueError("%s must be a whole number (got %r)."
                         % (_FIELD_LABELS.get(name, name), raw))


@web_bp.post("/generate")
def generate():
    form = request.form
    chapters = form.getlist("chapters") or None
    try:
        params = dict(
            level=form.get("level", "9"),
            subject=form.get("subject", "Mathematics"),
            chapters=chapters,
            mcq_count=_int(form, "mcq_count", 10),
            short_count=_int(form, "short_count", 10),
            long_count=_int(form, "long_count", 3),
            mcq_marks=_int(form, "mcq_marks", 1),
            short_marks=_int(form, "short_marks", 2),
            long_marks=_int(form, "long_marks", 5),
            school=form.get("school") or "Punjab Test Studio",
            title=form.get("title") or "Chapter Wise Assessment",
            board=form.get("board") or None,
            medium=form.get("medium") or "English Medium",
            time_allowed=_int(form, "time_allowed", 90),
            passing=_int(form, "passing", 40))
        seed = random.SystemRandom().randrange(1, 2 ** 31)
        paper = _build(params, seed)
    except ValueError as exc:
        abort(400, str(exc))
    token = _serializer().dumps({"p": params, "s": seed})
    _cache(token, paper)
    return redirect(url_for("web.paper", token=token))


@web_bp.get("/paper/<token>")
def paper(token):
    item = _get(token)
    return render_template(
        "paper.html", paper=item, token=token,
        text=paper_text(item), key=key_text(item),
        show_key=request.args.get("key") == "1")


def _download(text, filename):
    from flask import Response
    return Response(text, mimetype="text/plain; charset=utf-8",
                    headers={"Content-Disposition":
                             "attachment; filename=%s" % filename})


@web_bp.get("/paper/<token>/paper.txt")
def paper_download(token):
    item = _get(token)
    return _download(paper_text(item), file_slug(item) + ".txt")


@web_bp.get("/paper/<token>/key.txt")
def key_download(token):
    item = _get(token)
    return _download(key_text(item), file_slug(item) + "-key.txt")


@web_bp.post("/paper/<token>/save")
def paper_save(token):
    save_test(_get(token), _saved_path())
    return redirect(url_for("web.saved"))


@web_bp.get("/saved")
def saved():
    items = read_saved(_saved_path())
    return render_template("saved.html", saved=items,
                           level_label=level_label)


@web_bp.post("/saved/<int:index>/delete")
def saved_delete(index):
    try:
        delete_saved(index, _saved_path())
    except IndexError:
        abort(404)
    return redirect(url_for("web.saved"))


@web_bp.get('/saved/<int:index>/open')
def saved_open(index):
    row = db().execute('SELECT id FROM papers WHERE owner=? ORDER BY id LIMIT 1 OFFSET ?',
                       (g.user['id'], index)).fetchone()
    if row is None:
        abort(404)
    return redirect(url_for('web.paper', token=_serializer().dumps({'saved': row['id']})))


@web_bp.get('/paper/<token>/paper.pdf')
def pdf_download(token):
    from flask import Response
    from .pdf_export import paper_pdf
    item = _get(token)
    return Response(paper_pdf(item), mimetype='application/pdf', headers={
        'Content-Disposition': 'attachment; filename="%s.pdf"' % file_slug(item)})

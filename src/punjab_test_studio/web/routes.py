"""HTML routes — the browser interface of the Studio."""

import json
import random
import secrets
import threading

from flask import (Blueprint, abort, current_app, g, redirect,
                   render_template, request, url_for)
from itsdangerous import BadSignature, URLSafeTimedSerializer

from ..core import (boards_for, chapters_of, file_slug, generate_paper,
                    key_text, level_label, paper_text, subjects_of)
from ..core.constants import LEVEL_LABELS, LEVEL_ORDER, PRESETS

from .auth import _check_rate_limit, db, delete_saved, read_saved, save_test
from .billing import (
    DuplicateGenerationError,
    QuotaExceededError,
    commit_generation_credit,
    get_entitlement_status,
    release_generation_credit,
    reserve_generation_credit,
)
from .institutes import get_active_membership, resolve_requested_institute_id
from .drive_sync import DriveSyncError, download_authorized_library_book
from .questions_bank import ReviewedShortageError, generate_reviewed_paper
from .papers import (
    FinalizedPaperError,
    ReplacementRateLimitError,
    RevisionConflictError,
    create_paper_document,
    delete_paper_document,
    finalize_paper_document,
    get_paper_document,
    list_document_revisions,
    list_workspace_documents,
    reorder_draft_question,
    replace_draft_question,
    update_draft_document,
)

web_bp = Blueprint("web", __name__)
_PAPERS = {}
_CACHE_LOCK = threading.Lock()
_MAX_PAPERS = 200
_SEED_LOCK = threading.Lock()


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


def _resolve_paper(token):
    """Load an immutable persisted paper_document first, or fall back to legacy signed token."""
    try:
        doc = get_paper_document(token, user=g.user)
        return doc["paper"], doc
    except KeyError:
        pass

    try:
        data = _serializer().loads(token, max_age=7 * 24 * 3600)
        if "saved" in data:
            row = db().execute(
                "SELECT owner, institute_id, body FROM papers WHERE id=?",
                (data["saved"],),
            ).fetchone()
            if row is None:
                abort(404)
            if row["institute_id"] is None:
                if row["owner"] != g.user["id"]:
                    abort(404)
            else:
                if get_active_membership(g.user["id"], row["institute_id"]) is None:
                    abort(404)
            return json.loads(row["body"]), None
        paper = _PAPERS.get(token)
        if paper is not None:
            return paper, None
        paper = _build(data["p"], data["s"])
    except (BadSignature, KeyError, TypeError, ValueError):
        abort(404)
    _cache(token, paper)
    return paper, None


def _get(token):
    paper, _doc = _resolve_paper(token)
    return paper


def _active_inst_id():
    inst = (getattr(g, "workspace", None) or {}).get("institute")
    return inst["institute_id"] if inst else None


@web_bp.get("/")
def index():
    level = LEVEL_ORDER[0]
    entitlement = get_entitlement_status(g.user, institute_id=_active_inst_id())
    return render_template(
        "index.html", levels=LEVEL_ORDER, labels=LEVEL_LABELS,
        subjects=subjects_of(level), boards=boards_for(level),
        chapters=chapters_of(level, subjects_of(level)[0]),
        presets=PRESETS, entitlement=entitlement,
        idempotency_key=secrets.token_urlsafe(24),
        notice=request.args.get("notice"))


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
    inst_id = resolve_requested_institute_id(form.get("institute_id"))
    if not _check_rate_limit("gen-rate", str(g.user["id"]), limit=60, window_seconds=3600):
        abort(429, "Generation rate limit reached. Please wait before creating more papers.")

    idem_key = (form.get("idempotency_key") or "").strip() or secrets.token_urlsafe(24)
    try:
        reservation = reserve_generation_credit(
            g.user,
            idempotency_key=idem_key,
            requested_credits=1,
            institute_id=inst_id,
        )
    except QuotaExceededError as exc:
        return render_template("errors/400.html", message=str(exc)), 402
    except DuplicateGenerationError as exc:
        return render_template("errors/400.html", message=str(exc)), 409

    if reservation["replayed"]:
        return redirect(url_for("web.paper", token=reservation["result_token"]))

    req_id = reservation["request_id"]
    chapters = form.getlist("chapters") or None
    generation_mode = (form.get("generation_mode") or "legacy_practice").strip()
    edition = (form.get("edition") or "").strip()
    try:
        if generation_mode == "reviewed_only":
            paper = generate_reviewed_paper(
                level=form.get("level", "9"),
                subject=form.get("subject", "Mathematics"),
                chapters=chapters,
                mcq_count=_int(form, "mcq_count", 10),
                short_count=_int(form, "short_count", 10),
                long_count=_int(form, "long_count", 3),
                mcq_marks=_int(form, "mcq_marks", 1),
                short_marks=_int(form, "short_marks", 2),
                long_marks=_int(form, "long_marks", 5),
                school=form.get("school") or "ITONIX Test Studio",
                title=form.get("title") or "Chapter Wise Assessment",
                board=form.get("board") or None,
                medium=form.get("medium") or "English Medium",
                edition=edition,
                time_allowed=_int(form, "time_allowed", 90),
                passing=_int(form, "passing", 40),
                institute_id=inst_id,
            )
        else:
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
                school=form.get("school") or "ITONIX Test Studio",
                title=form.get("title") or "Chapter Wise Assessment",
                board=form.get("board") or None,
                medium=form.get("medium") or "English Medium",
                time_allowed=_int(form, "time_allowed", 90),
                passing=_int(form, "passing", 40))
            seed = random.SystemRandom().randrange(1, 2 ** 31)
            paper = _build(params, seed)
            paper["generation_mode"] = "legacy_practice"
        doc = create_paper_document(
            paper,
            owner_user_id=g.user["id"],
            institute_id=inst_id,
            status="draft",
            change_summary="Initial generation",
        )
    except ReviewedShortageError as exc:
        release_generation_credit(req_id, error_message=str(exc))
        return render_template("errors/400.html", message=str(exc)), 422
    except ValueError as exc:
        release_generation_credit(req_id, error_message=str(exc))
        abort(400, str(exc))
    except Exception as exc:
        release_generation_credit(req_id, error_message=str(exc))
        raise

    commit_generation_credit(req_id, result_token=doc["public_id"])
    return redirect(url_for("web.paper", token=doc["public_id"]))


@web_bp.get("/paper/<token>")
def paper(token):
    item, doc = _resolve_paper(token)
    return render_template(
        "paper.html", paper=item, token=token, doc=doc,
        text=paper_text(item), key=key_text(item),
        show_key=request.args.get("key") == "1",
        notice=request.args.get("notice"),
        error=request.args.get("error"))


@web_bp.get("/paper/<public_id>/edit")
def paper_edit_page(public_id):
    try:
        doc = get_paper_document(public_id, user=g.user, require_edit=True)
    except KeyError:
        abort(404)
    except PermissionError as exc:
        abort(403, str(exc))
    if doc["status"] != "draft":
        return redirect(url_for("web.paper", token=public_id,
                                error="Finalized papers are locked and cannot be edited."))
    revisions = list_document_revisions(public_id, user=g.user)
    return render_template(
        "paper_edit.html",
        doc=doc,
        paper=doc["paper"],
        revisions=revisions,
        notice=request.args.get("notice"),
        error=request.args.get("error"),
    )


@web_bp.post("/paper/<public_id>/edit")
def paper_edit_submit(public_id):
    try:
        doc = get_paper_document(public_id, user=g.user, require_edit=True)
    except KeyError:
        abort(404)
    except PermissionError as exc:
        abort(403, str(exc))

    form = request.form
    try:
        expected_rev = int(form.get("expected_revision") or "0")
    except ValueError:
        abort(400, "Invalid revision number.")

    snap = doc["paper"]
    mcqs_payload = []
    for i in range(len(snap["mcqs"])):
        opts = [form.get(f"mcq_{i}_opt_{j}", "") for j in range(4)]
        ans_idx_raw = form.get(f"mcq_{i}_ans_idx", "")
        if ans_idx_raw.isdigit() and 0 <= int(ans_idx_raw) < 4:
            ans = opts[int(ans_idx_raw)].strip()
        else:
            ans = form.get(f"mcq_{i}_answer", "")
        mcqs_payload.append({
            "text": form.get(f"mcq_{i}_text", ""),
            "options": opts,
            "answer": ans,
            "marks": form.get(f"mcq_{i}_marks", snap["mcqs"][i]["marks"]),
        })

    shorts_payload = [
        {"text": form.get(f"short_{i}_text", ""), "marks": form.get(f"short_{i}_marks", snap["short_items"][i]["marks"])}
        for i in range(len(snap["short_items"]))
    ]
    longs_payload = [
        {"text": form.get(f"long_{i}_text", ""), "marks": form.get(f"long_{i}_marks", snap["long_items"][i]["marks"])}
        for i in range(len(snap["long_items"]))
    ]

    updates = {
        "title": form.get("title", snap["title"]),
        "school": form.get("school", snap["school"]),
        "time": form.get("time", snap["time"]),
        "passing": form.get("passing", snap["passing"]),
        "instructions": form.get("instructions", snap.get("instructions", "")),
        "mcqs": mcqs_payload,
        "shorts": shorts_payload,
        "longs": longs_payload,
    }
    try:
        update_draft_document(
            public_id, user=g.user, expected_revision=expected_rev,
            updates=updates, change_summary="Saved teacher edits",
        )
    except RevisionConflictError as exc:
        return redirect(url_for("web.paper_edit_page", public_id=public_id, error=str(exc)))
    except (FinalizedPaperError, ValueError) as exc:
        return redirect(url_for("web.paper_edit_page", public_id=public_id, error=str(exc)))
    return redirect(url_for("web.paper_edit_page", public_id=public_id, notice="Draft changes saved (0 credits used)."))


@web_bp.post("/paper/<public_id>/replace")
def paper_replace_question(public_id):
    form = request.form
    try:
        expected_rev = int(form.get("expected_revision") or "0")
        index = int(form.get("index") or "-1")
        replace_draft_question(
            public_id, user=g.user, expected_revision=expected_rev,
            kind=form.get("kind", ""), index=index,
        )
    except KeyError:
        abort(404)
    except PermissionError as exc:
        abort(403, str(exc))
    except (RevisionConflictError, ReplacementRateLimitError, FinalizedPaperError, ValueError) as exc:
        return redirect(url_for("web.paper_edit_page", public_id=public_id, error=str(exc)))
    return redirect(url_for("web.paper_edit_page", public_id=public_id, notice="Question replaced (0 credits used)."))


@web_bp.post("/paper/<public_id>/reorder")
def paper_reorder_question(public_id):
    form = request.form
    try:
        expected_rev = int(form.get("expected_revision") or "0")
        index = int(form.get("index") or "-1")
        reorder_draft_question(
            public_id, user=g.user, expected_revision=expected_rev,
            kind=form.get("kind", ""), index=index, direction=form.get("direction", ""),
        )
    except KeyError:
        abort(404)
    except PermissionError as exc:
        abort(403, str(exc))
    except (RevisionConflictError, FinalizedPaperError, ValueError) as exc:
        return redirect(url_for("web.paper_edit_page", public_id=public_id, error=str(exc)))
    return redirect(url_for("web.paper_edit_page", public_id=public_id, notice="Question order updated."))


@web_bp.post("/paper/<public_id>/finalize")
def paper_finalize(public_id):
    try:
        expected_rev = int(request.form.get("expected_revision") or "0")
        finalize_paper_document(public_id, user=g.user, expected_revision=expected_rev)
    except KeyError:
        abort(404)
    except PermissionError as exc:
        abort(403, str(exc))
    except (RevisionConflictError, FinalizedPaperError, ValueError) as exc:
        return redirect(url_for("web.paper", token=public_id, error=str(exc)))
    return redirect(url_for("web.paper", token=public_id, notice="Paper finalized and locked."))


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
    docs = list_workspace_documents(g.user, institute_id=_active_inst_id())
    return render_template("saved.html", saved=items, documents=docs,
                           level_label=level_label)


@web_bp.post("/documents/<public_id>/delete")
def document_delete(public_id):
    try:
        delete_paper_document(public_id, user=g.user)
    except KeyError:
        abort(404)
    except PermissionError as exc:
        abort(403, str(exc))
    return redirect(url_for("web.saved"))


@web_bp.post("/saved/<int:index>/delete")
def saved_delete(index):
    try:
        delete_saved(index, _saved_path())
    except IndexError:
        abort(404)
    return redirect(url_for("web.saved"))


@web_bp.get('/saved/<int:index>/open')
def saved_open(index):
    inst = (getattr(g, 'workspace', None) or {}).get('institute')
    if inst is None:
        row = db().execute(
            'SELECT id FROM papers WHERE owner=? AND institute_id IS NULL ORDER BY id LIMIT 1 OFFSET ?',
            (g.user['id'], index),
        ).fetchone()
    else:
        row = db().execute(
            'SELECT id FROM papers WHERE institute_id=? ORDER BY id LIMIT 1 OFFSET ?',
            (inst['institute_id'], index),
        ).fetchone()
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


@web_bp.get('/library/books/<int:book_id>/download')
def library_book_download(book_id):
    from io import BytesIO
    from flask import send_file
    try:
        data, filename = download_authorized_library_book(book_id, user=g.user)
    except KeyError:
        abort(404)
    except PermissionError as exc:
        abort(403, str(exc))
    except (FileNotFoundError, DriveSyncError) as exc:
        abort(400, str(exc))
    return send_file(BytesIO(data), mimetype='application/pdf', as_attachment=True, download_name=filename)

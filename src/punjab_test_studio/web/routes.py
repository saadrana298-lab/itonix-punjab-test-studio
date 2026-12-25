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
    get_plan,
    release_generation_credit,
    reserve_generation_credit,
)
from .institutes import get_active_membership, resolve_requested_institute_id
from .branding import (
    get_branding_profile,
    read_logo_bytes,
    resolve_paper_branding_snapshot,
    save_branding_profile,
)
from .drive_sync import DriveSyncError, download_authorized_library_book, list_library_books
from .patterns import create_pattern, delete_pattern, get_pattern, list_patterns
from .pdf_export import is_rtl_or_urdu_paper
from .permissions import CONTENT_ADMIN_ROLES, has_platform_role
from .questions_bank import ReviewedShortageError
from .versions import generate_paper_set, get_paper_set_versions
from .papers import (
    FinalizedPaperError,
    ReplacementRateLimitError,
    RevisionConflictError,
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
    if not g.user:
        premium = get_plan("premium_teacher")
        price = premium["price_display"].replace("PKR ", "Rs. ") if premium else "Contact us"
        return render_template("home.html", price=price)
    req_level = (request.args.get("level") or "").strip()
    level = req_level if req_level in LEVEL_ORDER else LEVEL_ORDER[0]
    subjects = subjects_of(level)
    req_subject = (request.args.get("subject") or "").strip()
    selected_subject = req_subject if req_subject in subjects else subjects[0]
    req_medium = (request.args.get("medium") or "").strip()
    selected_medium = req_medium if req_medium in ("English Medium", "Urdu Medium", "Bilingual") else "English Medium"
    inst_id = _active_inst_id()
    entitlement = get_entitlement_status(g.user, institute_id=inst_id)
    saved_patterns = list_patterns(user=g.user, institute_id=inst_id)
    return render_template(
        "index.html", levels=LEVEL_ORDER, labels=LEVEL_LABELS,
        selected_level=level, selected_subject=selected_subject, selected_medium=selected_medium,
        subjects=subjects, boards=boards_for(level),
        chapters=chapters_of(level, selected_subject),
        presets=PRESETS, entitlement=entitlement,
        saved_patterns=saved_patterns,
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
    chapters = form.getlist("chapters") or None
    if form.get("explicit_chapters") and not chapters:
        abort(400, "Choose one or more chapters. Use Select all for the full syllabus.")
    if not _check_rate_limit("gen-rate", str(g.user["id"]), limit=60, window_seconds=3600):
        abort(429, "Generation rate limit reached. Please wait before creating more papers.")

    try:
        version_count = _int(form, "version_count", 1)
    except ValueError as exc:
        abort(400, str(exc))
    if not 1 <= version_count <= 3:
        abort(400, "Version count must be 1, 2, or 3.")

    idem_key = (form.get("idempotency_key") or "").strip() or secrets.token_urlsafe(24)
    try:
        reservation = reserve_generation_credit(
            g.user,
            idempotency_key=idem_key,
            requested_credits=version_count,
            institute_id=inst_id,
        )
    except QuotaExceededError as exc:
        return render_template(
            "errors/400.html",
            code=402,
            heading="Free plan limit reached",
            message=str(exc),
            hint="No credit was deducted. Reopening, editing, printing, or downloading your existing papers is always free.",
            action_url=url_for("billing.dashboard"),
            action_label="View plan & upgrade",
        ), 402
    except DuplicateGenerationError as exc:
        return render_template(
            "errors/400.html",
            code=409,
            heading="Submission already processed",
            message=str(exc),
            hint="Return to the Paper Builder to submit a fresh generation request.",
        ), 409

    if reservation["replayed"]:
        return redirect(url_for("web.paper", token=reservation["result_token"]))

    req_id = reservation["request_id"]
    generation_mode = (form.get("generation_mode") or ("reviewed_only" if current_app.config.get("CURRENT_TEXTBOOKS_ONLY") else "legacy_practice")).strip()
    edition = (form.get("edition") or "").strip()
    exam_year = (form.get("exam_year") or "").strip()
    use_alt = form.get("use_alternate_questions") == "1"
    pattern_raw = (form.get("pattern_id") or "").strip()
    try:
        if pattern_raw.isdigit():
            pat = get_pattern(int(pattern_raw), user=g.user)
            level = pat["level"]
            subject = pat["subject"]
            pattern_def = pat["definition"]
            board = pat["board"] or (form.get("board") or None)
            medium = pat["medium"] or (form.get("medium") or "English Medium")
            time_allowed = pat["time_allowed"]
            passing = pat["passing_percent"]
            exam_year = exam_year or pat.get("exam_year", "")
            pattern_id = pat["id"]
            if chapters and (form.get("level", level) != level or form.get("subject", subject) != subject):
                raise ValueError("Choose a pattern for the selected class and subject, or use custom settings.")
        else:
            level = form.get("level", "9")
            subject = form.get("subject", "Mathematics")
            mcq_c = _int(form, "mcq_count", 10)
            short_c = _int(form, "short_count", 10)
            long_c = _int(form, "long_count", 3)
            attempt_s = _int(form, "attempt_short", short_c) if (form.get("attempt_short") or "").strip() else short_c
            attempt_l = _int(form, "attempt_long", long_c) if (form.get("attempt_long") or "").strip() else long_c
            sections = []
            if mcq_c > 0:
                sections.append({"kind": "mcq", "print_count": mcq_c, "attempt_count": mcq_c,
                                 "marks_each": _int(form, "mcq_marks", 1)})
            if short_c > 0:
                sections.append({"kind": "short", "print_count": short_c, "attempt_count": attempt_s,
                                 "marks_each": _int(form, "short_marks", 2)})
            if long_c > 0:
                sections.append({"kind": "long", "print_count": long_c, "attempt_count": attempt_l,
                                 "marks_each": _int(form, "long_marks", 5)})
            pattern_def = {"sections": sections}
            board = form.get("board") or None
            medium = form.get("medium") or "English Medium"
            time_allowed = _int(form, "time_allowed", 90)
            passing = _int(form, "passing", 40)
            pattern_id = None

        paper_set = generate_paper_set(
            user=g.user,
            level=level,
            subject=subject,
            chapters=chapters,
            pattern_def=pattern_def,
            version_count=version_count,
            generation_mode=generation_mode,
            use_alternate_questions=use_alt,
            school=form.get("school") or "ITONIX Test Studio",
            title=form.get("title") or "Chapter Wise Assessment",
            board=board,
            medium=medium,
            edition=edition,
            exam_year=exam_year,
            time_allowed=time_allowed,
            passing=passing,
            institute_id=inst_id,
            pattern_id=pattern_id,
            show_marking_table=(form.get("show_marking_table") == "1"),
            branding=resolve_paper_branding_snapshot(g.user, institute_id=inst_id),
        )
        doc = paper_set["documents"][0]
    except KeyError:
        release_generation_credit(req_id, error_message="Pattern not found")
        abort(404)
    except ReviewedShortageError as exc:
        release_generation_credit(req_id, error_message=str(exc))
        shortage_hint = (
            "No credit was charged. This selection requires reviewed, page-cited questions from a current textbook. "
            "A library PDF alone does not supply questions. Check the medium, edition and chapters, "
            "or ask an administrator to publish the book and review the questions."
            if current_app.config.get("CURRENT_TEXTBOOKS_ONLY") else
            "No credit was charged. Switch Question source to 'Legacy practice bank', lower the requested counts, "
            "or add & approve reviewed textbook questions first."
        )
        return render_template(
            "errors/400.html",
            code=422,
            heading="Not enough reviewed questions available",
            message=str(exc),
            hint=shortage_hint,
            action_url=url_for("admin.reviewed_questions_page") if has_platform_role(g.user, CONTENT_ADMIN_ROLES) else None,
            action_label="Open Reviewed Questions" if has_platform_role(g.user, CONTENT_ADMIN_ROLES) else None,
        ), 422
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
    sibling_versions = (
        get_paper_set_versions(doc["paper_set_id"], user=g.user)
        if (doc and doc.get("paper_set_id")) else []
    )
    return render_template(
        "paper.html", paper=item, token=token, doc=doc,
        sibling_versions=sibling_versions,
        is_rtl_paper=is_rtl_or_urdu_paper(item),
        text=paper_text(item), key=key_text(item),
        show_key=request.args.get("key") == "1",
        notice=request.args.get("notice"),
        error=request.args.get("error"))


@web_bp.get("/paper/<token>/logo")
def paper_logo(token):
    from io import BytesIO
    from flask import send_file
    item = _get(token)
    key = ((item.get("branding") or {}).get("logo_storage_key") or "").strip()
    if not key:
        abort(404)
    try:
        data = read_logo_bytes(key)
    except KeyError:
        abort(404)
    return send_file(BytesIO(data), mimetype="image/png")


@web_bp.get("/branding")
def branding_page():
    inst_id = _active_inst_id()
    entitlement = get_entitlement_status(g.user, institute_id=inst_id)
    profile = get_branding_profile(
        user_id=(None if inst_id else g.user["id"]),
        institute_id=inst_id,
    )
    return render_template(
        "branding.html",
        entitlement=entitlement,
        profile=profile,
        notice=request.args.get("notice"),
        error=request.args.get("error"),
    )


@web_bp.post("/branding")
def branding_save_page():
    inst_id = _active_inst_id()
    upload = request.files.get("logo")
    logo_bytes = upload.read() if (upload and upload.filename) else None
    try:
        save_branding_profile(
            user=g.user,
            payload=dict(request.form),
            logo_bytes=logo_bytes,
            institute_id=inst_id,
        )
    except PermissionError as exc:
        return redirect(url_for("web.branding_page", error=str(exc)))
    except ValueError as exc:
        return redirect(url_for("web.branding_page", error=str(exc)))
    return redirect(url_for("web.branding_page", notice="Custom branding settings saved."))


@web_bp.get("/branding/logo")
def branding_current_logo():
    from io import BytesIO
    from flask import send_file
    inst_id = _active_inst_id()
    profile = get_branding_profile(
        user_id=(None if inst_id else g.user["id"]),
        institute_id=inst_id,
    )
    if not profile or not profile.get("logo_storage_key"):
        abort(404)
    try:
        data = read_logo_bytes(profile["logo_storage_key"])
    except KeyError:
        abort(404)
    return send_file(BytesIO(data), mimetype="image/png")


@web_bp.get("/patterns/grade-10-2027.json")
def grade10_practice_bank():
    import base64
    import gzip
    import os

    if not g.user:
        abort(401)
    encoded = os.environ.get("ITONIX_SSC_2027_PRACTICE_V1")
    if not encoded:
        abort(404)
    raw = gzip.decompress(base64.b64decode(encoded, validate=True))
    return current_app.response_class(
        raw, mimetype="application/json", headers={"Cache-Control": "private, no-store"}
    )


@web_bp.get("/patterns")
def patterns_page():
    inst_id = _active_inst_id()
    items = list_patterns(user=g.user, institute_id=inst_id)
    return render_template(
        "patterns.html",
        patterns=items,
        levels=LEVEL_ORDER,
        labels=LEVEL_LABELS,
        subjects=subjects_of(LEVEL_ORDER[0]),
        notice=request.args.get("notice"),
        error=request.args.get("error"),
    )


@web_bp.post("/patterns")
def patterns_create_page():
    form = request.form
    inst_id = _active_inst_id()
    try:
        mcq_c = _int(form, "mcq_count", 12)
        short_c = _int(form, "short_count", 8)
        attempt_s = _int(form, "attempt_short", 5)
        long_c = _int(form, "long_count", 3)
        attempt_l = _int(form, "attempt_long", 2)
        sections = []
        if mcq_c > 0:
            sections.append({"kind": "mcq", "print_count": mcq_c, "attempt_count": mcq_c,
                             "marks_each": _int(form, "mcq_marks", 1)})
        if short_c > 0:
            sections.append({"kind": "short", "print_count": short_c, "attempt_count": attempt_s,
                             "marks_each": _int(form, "short_marks", 2)})
        if long_c > 0:
            sections.append({"kind": "long", "print_count": long_c, "attempt_count": attempt_l,
                             "marks_each": _int(form, "long_marks", 9)})
        create_pattern({
            "name": form.get("name", ""),
            "level": form.get("level", "9"),
            "subject": form.get("subject", "Physics"),
            "medium": form.get("medium", "English Medium"),
            "board": form.get("board", ""),
            "exam_year": form.get("exam_year", ""),
            "time_allowed": _int(form, "time_allowed", 120),
            "passing_percent": _int(form, "passing_percent", 40),
            "sections": sections,
        }, user=g.user, institute_id=inst_id)
    except (ValueError, PermissionError) as exc:
        return redirect(url_for("web.patterns_page", error=str(exc)))
    return redirect(url_for("web.patterns_page", notice="Pattern template saved."))


@web_bp.post("/patterns/<int:pattern_id>/delete")
def patterns_delete_page(pattern_id):
    try:
        delete_pattern(pattern_id, user=g.user)
    except KeyError:
        abort(404)
    except PermissionError as exc:
        abort(403, str(exc))
    return redirect(url_for("web.patterns_page", notice="Pattern removed."))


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


@web_bp.get('/library')
def textbook_library():
    from ..core.books import load_catalog
    level_filter = (request.args.get('level') or '').strip()
    if level_filter and level_filter not in LEVEL_ORDER:
        level_filter = ''
    medium_filter = (request.args.get('medium') or '').strip()
    if medium_filter not in ('', 'English Medium', 'Urdu Medium', 'Bilingual'):
        medium_filter = ''
    query = (request.args.get('q') or '').strip()
    q_low = query.lower()

    published = list_library_books(include_unpublished=False)
    filtered_published = []
    for b in published:
        if level_filter and b.get('level') != level_filter:
            continue
        if medium_filter and (b.get('medium') or '') != medium_filter:
            continue
        if q_low and q_low not in f"{b.get('title', '')} {b.get('subject', '')} {b.get('edition', '')}".lower():
            continue
        item = dict(b)
        item['can_build'] = bool(item.get('level') in LEVEL_ORDER and item.get('subject') in subjects_of(item['level']))
        filtered_published.append(item)

    catalog_items = []
    for entry in load_catalog():
        lvl = entry.get('level') or ''
        subj = entry.get('subject') or ''
        med = entry.get('medium') or ''
        if level_filter and lvl != level_filter:
            continue
        if medium_filter and med and med != medium_filter:
            continue
        haystack = f"{entry.get('title', '')} {subj} {entry.get('edition', '')} {entry.get('filename', '')}".lower()
        if q_low and q_low not in haystack:
            continue
        item = dict(entry)
        item['chapters'] = chapters_of(lvl, subj) if (lvl in LEVEL_ORDER and subj in subjects_of(lvl)) else []
        item['can_build'] = bool(item['chapters'])
        catalog_items.append(item)

    return render_template(
        'library.html',
        levels=LEVEL_ORDER,
        labels=LEVEL_LABELS,
        level_filter=level_filter,
        medium_filter=medium_filter,
        query=query,
        published_books=filtered_published,
        catalog_books=catalog_items,
    )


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

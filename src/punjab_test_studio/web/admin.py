"""Admin Panel — books folder, manual book add, manual questions.

Pages (HTML)
------------
GET  /admin                       dashboard: books folder summary
GET  /admin/books                 every book (catalog + manual),
                                  with Present / Not in folder status
POST /admin/books/upload          add a book manually (PDF upload
                                  and/or book details form)
POST /admin/books/import          copy every PDF from a local
                                  folder into the books folder
POST /admin/books/<id>/delete     remove a manually added book
GET  /admin/books/<file>/download download a book file that is
                                  present in the books folder
GET  /admin/questions             manually added questions, per
                                  level + subject
POST /admin/questions/add         add one MCQ / short / long question
POST /admin/questions/bulk        bulk-add pasted questions
POST /admin/questions/delete      remove one manual question
GET  /admin/login                 password form (only when
                                  $PTS_ADMIN_PASSWORD is set)
POST /admin/login                 check the password

JSON API (same features, for scripts)
-------------------------------------
GET    /api/v1/admin/summary
GET    /api/v1/admin/books
POST   /api/v1/admin/books            JSON book details (no file)
POST   /api/v1/admin/books/upload     multipart PDF + fields
DELETE /api/v1/admin/books/<id>
POST   /api/v1/admin/books/import     {"folder": "..."}
GET    /api/v1/admin/questions?level=9&subject=Physics
POST   /api/v1/admin/questions        {"level","subject","kind",...}
DELETE /api/v1/admin/questions        {"level","subject","kind","index"}

Access: a signed-in account must authenticate with ``PTS_ADMIN_PASSWORD``.
The resulting session covers pages and API calls; mutations require CSRF.
Without a configured admin password, admin access is disabled.
"""

from pathlib import Path
import secrets

from flask import (Blueprint, abort, current_app, g, jsonify, redirect,
                   render_template, request, send_file, session,
                   url_for)

from ..core import (add_book, add_question, add_questions_bulk,
                    books_summary, delete_book, delete_question,
                    import_books_from_folder, list_books,
                    read_custom_questions, subjects_of)
from ..core.constants import LEVEL_LABELS, LEVEL_ORDER
from .auth import csrf_token, start_session

admin_bp = Blueprint("admin", __name__)
admin_api_bp = Blueprint("admin_api", __name__)


def _base():
    return current_app.config.get("BOOKS_PATH")


def _password():
    return current_app.config.get("ADMIN_PASSWORD") or ""


def _authed():
    return bool(_password()) and session.get("pts_admin") is True


@admin_bp.before_request
def _guard_page():
    if request.endpoint in ("admin.login", "admin.login_post"):
        return None
    if not _authed():
        return redirect(url_for("admin.login"))
    return None


@admin_api_bp.before_request
def _guard_api():
    if not _password():
        return jsonify({"error": "Admin access is disabled."}), 403
    if session.get("pts_admin") is True:
        return None
    return jsonify({"error": "Admin password required."}), 401


# ------------------------------------------------------------- pages

@admin_bp.get("/login")
def login():
    if not _password():
        return render_template("admin/login.html", error=None, disabled=True), 403
    if _authed():
        return redirect(url_for("admin.dashboard"))
    return render_template("admin/login.html", error=None)


@admin_bp.post("/login")
def login_post():
    if not _password():
        return render_template("admin/login.html", error=None, disabled=True), 403
    if _password() and secrets.compare_digest(request.form.get("password", "").encode(), _password().encode()):
        start_session(g.user['id'])
        csrf_token()
        session["pts_admin"] = True
        return redirect(url_for("admin.dashboard"))
    return render_template("admin/login.html",
                           error="Wrong password."), 401


@admin_bp.post("/lock")
def lock():
    # Revoke the elevated cookie, including copies, while keeping the teacher signed in.
    start_session(g.user['id'])
    csrf_token()
    return redirect(url_for("admin.login"))


@admin_bp.get("/")
def dashboard():
    return render_template(
        "admin/dashboard.html", summary=books_summary(_base()),
        password_set=bool(_password()))


@admin_bp.get("/books")
def books():
    items = list_books(_base())
    level = request.args.get("level", "")
    query = (request.args.get("q") or "").lower()
    if level:
        items = [i for i in items if i.get("level") == level]
    if query:
        items = [i for i in items if query in
                 (i.get("title", "") + " " + i.get("file", "")).lower()]
    return render_template(
        "admin/books.html", books=items, levels=LEVEL_ORDER,
        labels=LEVEL_LABELS, level=level, query=query,
        summary=books_summary(_base()),
        imported=request.args.get("imported", type=int),
        skipped=request.args.get("skipped", type=int))


@admin_bp.post("/books/upload")
def books_upload():
    upload = request.files.get("pdf")
    file_bytes = filename = None
    if upload and upload.filename:
        if not upload.filename.lower().endswith(".pdf"):
            abort(400, "Only PDF book files are accepted.")
        file_bytes = upload.read()
        if not file_bytes.startswith(b"%PDF-"):
            abort(400, "Invalid PDF file signature.")
        filename = upload.filename
    meta = {name: request.form.get(name, "") for name in
            ("title", "level", "subject", "author", "publisher",
             "edition", "year", "medium", "chapters")}
    if not meta["title"] and filename:
        meta["title"] = Path(filename).stem.replace(
            "-", " ").replace("_", " ").title()
    try:
        add_book(meta, file_bytes=file_bytes, filename=filename,
                 base=_base())
    except ValueError as exc:
        abort(400, str(exc))
    return redirect(url_for("admin.books"))


@admin_bp.post("/books/import")
def books_import():
    if not current_app.config.get("ALLOW_LOCAL_IMPORT"):
        abort(403)
    folder = request.form.get("folder", "").strip()
    try:
        result = import_books_from_folder(folder, _base())
    except ValueError as exc:
        abort(400, str(exc))
    return redirect(url_for(
        "admin.books", imported=result["copied"],
        skipped=result["skipped"]))


@admin_bp.post("/books/<book_id>/delete")
def books_delete(book_id):
    try:
        delete_book(book_id, _base())
    except KeyError:
        abort(404)
    return redirect(url_for("admin.books"))


@admin_bp.get("/books/file/<path:relpath>")
def books_download(relpath):
    if current_app.config.get('CLOUD_STORAGE'):
        from io import BytesIO
        from .cloud_books import download_book
        from vercel.blob import BlobNotFoundError
        try:
            data, filename = download_book(relpath)
        except (KeyError, BlobNotFoundError):
            abort(404)
        return send_file(BytesIO(data), mimetype='application/pdf',
                         as_attachment=True, download_name=filename)
    base = Path(_base())
    target = (base / relpath).resolve()
    if base.resolve() not in target.parents or not target.is_file():
        abort(404)
    return send_file(str(target), as_attachment=True)


@admin_bp.get("/questions")
def questions():
    level = request.args.get("level", LEVEL_ORDER[0])
    subjects = subjects_of(level)
    subject = request.args.get("subject", subjects[0])
    bank = read_custom_questions(_base()).get(
        "%s|%s" % (level, subject), {"mcq": [], "short": [], "long": []})
    return render_template(
        "admin/questions.html", levels=LEVEL_ORDER, labels=LEVEL_LABELS,
        level=level, subjects=subjects, subject=subject, bank=bank)


@admin_bp.post("/questions/add")
def questions_add():
    level = request.form.get("level", "")
    subject = request.form.get("subject", "")
    kind = request.form.get("kind", "")
    try:
        if kind == "mcq":
            payload = {
                "question": request.form.get("question", ""),
                "options": [request.form.get("option%d" % n, "")
                            for n in range(1, 5)],
                "answer": request.form.get("answer", "")}
        else:
            payload = {"question": request.form.get("question", "")}
        add_question(level, subject, kind, payload, _base())
    except ValueError as exc:
        abort(400, str(exc))
    return redirect(url_for("admin.questions", level=level,
                            subject=subject))


@admin_bp.post("/questions/bulk")
def questions_bulk():
    level = request.form.get("level", "")
    subject = request.form.get("subject", "")
    kind = request.form.get("kind", "")
    try:
        add_questions_bulk(level, subject, kind,
                           request.form.get("text", ""), _base())
    except ValueError as exc:
        abort(400, str(exc))
    return redirect(url_for("admin.questions", level=level,
                            subject=subject))


@admin_bp.post("/questions/delete")
def questions_delete():
    level = request.form.get("level", "")
    subject = request.form.get("subject", "")
    try:
        delete_question(level, subject, request.form.get("kind", ""),
                        int(request.form.get("index", -1)), _base())
    except (IndexError, ValueError):
        abort(404)
    return redirect(url_for("admin.questions", level=level,
                            subject=subject))


# --------------------------------------------------------------- API

@admin_api_bp.get("/summary")
def api_summary():
    return jsonify(books_summary(_base()))


@admin_api_bp.get("/books")
def api_books():
    return jsonify({"books": list_books(_base())})


@admin_api_bp.post("/books")
def api_books_add():
    body = request.get_json(silent=True) or {}
    try:
        book = add_book(body, base=_base())
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"book": book}), 201


@admin_api_bp.post("/books/upload")
def api_books_upload():
    upload = request.files.get("pdf")
    if not upload or not upload.filename:
        return jsonify({"error": "A PDF file field 'pdf' is "
                                 "required."}), 400
    if not upload.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF book files are "
                                 "accepted."}), 400
    content = upload.read()
    if not content.startswith(b"%PDF-"):
        abort(400, "Invalid PDF file signature.")
    meta = {name: request.form.get(name, "") for name in
            ("title", "level", "subject", "author", "publisher",
             "edition", "year", "medium", "chapters")}
    if not meta["title"]:
        meta["title"] = Path(upload.filename).stem.replace(
            "-", " ").replace("_", " ").title()
    try:
        book = add_book(meta, file_bytes=content,
                        filename=upload.filename, base=_base())
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"book": book}), 201


@admin_api_bp.delete("/books/<book_id>")
def api_books_delete(book_id):
    try:
        removed = delete_book(book_id, _base())
    except KeyError:
        return jsonify({"error": "No manual book %r." % book_id}), 404
    return jsonify({"removed": removed})


@admin_api_bp.post("/books/import")
def api_books_import():
    if not current_app.config.get("ALLOW_LOCAL_IMPORT"):
        abort(403)
    body = request.get_json(silent=True) or {}
    try:
        result = import_books_from_folder(body.get("folder", ""),
                                          _base())
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@admin_api_bp.get("/questions")
def api_questions():
    level = request.args.get("level", "")
    subject = request.args.get("subject", "")
    bank = read_custom_questions(_base()).get(
        "%s|%s" % (level, subject), {"mcq": [], "short": [], "long": []})
    return jsonify({"level": level, "subject": subject, "bank": bank})


@admin_api_bp.post("/questions")
def api_questions_add():
    body = request.get_json(silent=True) or {}
    try:
        entry = add_question(str(body.get("level", "")),
                             str(body.get("subject", "")),
                             str(body.get("kind", "")), body, _base())
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"added": entry}), 201


@admin_api_bp.delete("/questions")
def api_questions_delete():
    body = request.get_json(silent=True) or {}
    try:
        removed = delete_question(str(body.get("level", "")),
                                  str(body.get("subject", "")),
                                  str(body.get("kind", "")),
                                  int(body.get("index", -1)), _base())
    except (IndexError, TypeError, ValueError):
        return jsonify({"error": "No such manual question."}), 404
    return jsonify({"removed": removed})

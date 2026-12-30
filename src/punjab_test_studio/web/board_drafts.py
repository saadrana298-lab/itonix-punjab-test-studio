"""Owner-only Grade 10 snapshots. Do not interpret submitted text as HTML or bank data."""
import json
import secrets

from flask import Blueprint, abort, g, jsonify, request

from .database import db
from .auth import _check_rate_limit

drafts = Blueprint("board_drafts", __name__)
SUBJECTS = {"Pakistan Studies", "Physics", "Biology", "Chemistry", "Computer Science",
            "Mathematics", "English", "Urdu"}


def _text(value, limit):
    if not isinstance(value, str) or len(value) > limit or "\0" in value:
        abort(400, "Invalid draft field.")
    try:
        value.encode("utf-8")
    except UnicodeError:
        abort(400, "Invalid text.")
    return value


def _parse():
    if (request.content_length or 0) > 262144:
        abort(413)
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not isinstance(body.get("paper"), dict):
        abort(400)
    paper = body["paper"]
    title = _text(body.get("title"), 100).strip()
    subject = _text(paper.get("subject"), 40)
    lang = paper.get("lang")
    rows = paper.get("rows")
    if not title or subject not in SUBJECTS or lang not in ("en", "urdu"):
        abort(400)
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
        abort(400)
    clean = []
    for item in rows:
        if not isinstance(item, dict) or type(item.get("locked")) is not bool:
            abort(400)
        clean.append(dict(id=_text(item.get("id"), 128), question=_text(item.get("question"), 8000),
                          answer=_text(item.get("answer"), 8000), locked=item["locked"]))
    snapshot = json.dumps(dict(subject=subject, lang=lang, rows=clean,
                               seed=_text(paper.get("seed", ""), 100)), ensure_ascii=False)
    if len(snapshot.encode()) > 245760:
        abort(413)
    return title, subject, lang, snapshot, body.get("revision")


@drafts.before_request
def signed_in():
    if not g.user:
        abort(401)


@drafts.get("")
def listing():
    rows = db().execute(
        "SELECT id,title,subject,lang,revision,updated_at FROM board_drafts "
        "WHERE owner_id=? ORDER BY updated_at DESC,id", (g.user["id"],))
    return jsonify(drafts=[dict(r) for r in rows.fetchall()])


@drafts.get("/<key>")
def read(key):
    row = db().execute("SELECT * FROM board_drafts WHERE owner_id=? AND id=?",
                       (g.user["id"], key)).fetchone()
    if not row:
        abort(404)
    return jsonify(id=key, title=row["title"], revision=row["revision"],
                   paper=json.loads(row["snapshot"]))


@drafts.post("")
@drafts.put("/<key>")
def save(key=None):
    owner = g.user["id"]
    title, subject, lang, snapshot, revision = _parse()
    if not _check_rate_limit("board-write", str(owner), limit=120, window_seconds=60):
        abort(429)
    with db().transaction() as conn:
        conn.lock(f"board-drafts-{owner}")
        if key is None:
            if conn.execute("SELECT count(*) AS n FROM board_drafts WHERE owner_id=?",
                            (owner,)).fetchone()["n"] >= 100:
                abort(409, "Draft limit reached. Remove a draft before saving a new one.")
            key = secrets.token_urlsafe(18)
            conn.execute("INSERT INTO board_drafts(id,owner_id,title,subject,lang,snapshot,revision,updated_at) "
                         "VALUES(?,?,?,?,?,?,1,?)", (key, owner, title, subject, lang, snapshot, conn.ts()))
            return jsonify(id=key, revision=1), 201
        if type(revision) is not int or not 1 <= revision < 2147483647:
            abort(400)
        updated = conn.execute(
            "UPDATE board_drafts SET title=?,subject=?,lang=?,snapshot=?,updated_at=?,revision=revision+1 "
            "WHERE owner_id=? AND id=? AND revision=?",
            (title, subject, lang, snapshot, conn.ts(), owner, key, revision))
        if updated.rowcount != 1:
            if not conn.execute("SELECT 1 FROM board_drafts WHERE owner_id=? AND id=?", (owner,key)).fetchone():
                abort(404)
            abort(409, "A newer copy exists. Save a copy or reopen it.")
    return jsonify(id=key, revision=revision+1)


@drafts.delete("/<key>")
def remove(key):
    revision = request.args.get("revision", type=int)
    if not revision or not 1 <= revision < 2147483647:
        abort(400)
    with db().transaction() as conn:
        count = conn.execute("DELETE FROM board_drafts WHERE id=? AND owner_id=? AND revision=?",
                             (key, g.user["id"],revision)).rowcount
        if not count:
            abort(409, "This draft changed or is unavailable.")
    return "", 204

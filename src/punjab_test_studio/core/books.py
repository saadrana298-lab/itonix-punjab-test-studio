"""Books folder, book catalog and manually added books/questions.

New in 2.4.0 — the Admin Panel backend.

Layout
------
All book *files* live in one **books folder**::

    books/
      books_catalog.json     copy of the shipped catalog (for browsing)
      pctb/class-9/...       PCTB textbooks (PDF)
      pctb/class-10/...  pctb/class-11/...  pctb/class-12/...
      cambridge/igcse/...  cambridge/o-level/...  cambridge/a-level/...
      manual/                books uploaded from the Admin Panel
      custom_books.json      books registered manually (Admin Panel)
      custom_questions.json  questions typed in manually (Admin Panel)

The books folder is resolved, in order, from ``$PTS_BOOKS_DIR``,
``$PTS_DATA_DIR/books``, the project folder's ``books/`` (the normal
``python run.py`` layout), or ``./books`` in the working directory.
PDF files are **not** bundled inside the installable package — they
are far too large (the full collection is several GB). The shipped
catalog (``data/books_catalog.json``) lists every downloaded book
with the exact path it belongs at inside the books folder; copy the
PDFs there once (Admin Panel upload, Admin Panel "import from a
local folder", or ``scripts/import_books.py``) and the panel shows
them as present. The app never needs Google again either way: the
question banks built from the books ship inside the package.

Manually added questions are stored in ``custom_questions.json``
inside the books folder and are merged into paper generation by
:func:`punjab_test_studio.core.generators.get_questions`, so a book
added by hand really does feed the tests.
"""

import json
import os
import re
import shutil
from pathlib import Path

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CUSTOM_BOOKS_NAME = "custom_books.json"
CUSTOM_QUESTIONS_NAME = "custom_questions.json"


def _cloud():
    from flask import has_app_context, current_app
    if has_app_context() and current_app.config.get('CLOUD_STORAGE'):
        from ..web import cloud_books
        return cloud_books
    return None


def books_dir():
    """Resolve the books folder (see module docstring)."""
    env = os.environ.get("PTS_BOOKS_DIR")
    if env:
        return Path(env)
    data_dir = os.environ.get("PTS_DATA_DIR")
    if data_dir:
        return Path(data_dir) / "books"
    # Project layout: <root>/src/punjab_test_studio/core/books.py
    root = Path(__file__).resolve().parents[3]
    candidate = root / "books"
    if candidate.exists() or (root / "run.py").exists():
        return candidate
    return Path(os.getcwd()) / "books"


def _read_json(path, default):
    try:
        with Path(path).open(encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def _write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
    return path


def load_catalog():
    """The shipped catalog of every downloaded book (list of dicts)."""
    return _read_json(_DATA_DIR / "books_catalog.json", [])


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def _safe_name(filename):
    name = Path(str(filename)).name
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.")
    return name or "book.pdf"


# ---------------------------------------------------------------- books

def read_custom_books(base=None):
    backend = _cloud()
    if backend:
        return backend.read_custom_books(base)
    base = Path(base) if base else books_dir()
    items = _read_json(base / CUSTOM_BOOKS_NAME, [])
    return items if isinstance(items, list) else []


def list_books(base=None):
    """Catalog + custom books, each with a ``present`` file flag."""
    backend = _cloud()
    if backend:
        return backend.list_books(base)
    base = Path(base) if base else books_dir()
    out = []
    for entry in load_catalog():
        item = dict(entry)
        item["source"] = "catalog"
        item["present"] = bool(item.get("file")) and \
            (base / item["file"]).is_file()
        out.append(item)
    known = {item.get("file") for item in out}
    for entry in read_custom_books(base):
        item = dict(entry)
        # Older Windows builds stored "manual\\x.pdf"; normalise to "/".
        item["file"] = str(item.get("file") or "").replace("\\", "/")
        item["source"] = entry.get("source", "manual")
        item["present"] = bool(item.get("file")) and \
            (base / item["file"]).is_file()
        out.append(item)
        known.add(item.get("file"))
    # Files physically in the folder but not registered anywhere.
    if base.exists():
        for path in sorted(base.rglob("*.pdf")):
            # Always "/" so it matches catalog paths on Windows too.
            rel = path.relative_to(base).as_posix()
            if rel not in known:
                out.append({
                    "id": _slug(rel), "title": path.stem.replace(
                        "-", " ").replace("_", " ").title(),
                    "level": "", "subject": "", "file": rel,
                    "filename": path.name, "size_bytes": path.stat().st_size,
                    "status": "in-folder", "source": "folder",
                    "present": True})
    return out


def books_summary(base=None):
    items = list_books(base)
    present = [i for i in items if i["present"]]
    manual = [i for i in items if i["source"] != "catalog"]
    questions = read_custom_questions(base)
    return {
        "books_dir": "Private cloud storage" if _cloud() else str(Path(base) if base else books_dir()),
        "catalog_books": len([i for i in items
                              if i["source"] == "catalog"]),
        "total_books": len(items),
        "files_present": len(present),
        "manual_books": len(manual),
        "custom_questions": {
            kind: sum(len(bank.get(kind, []))
                      for bank in questions.values())
            for kind in ("mcq", "short", "long")},
    }


def add_book(meta, file_bytes=None, filename=None, base=None):
    """Register a book; optionally store its PDF in the books folder.

    ``meta`` keys: title, level, subject, author, publisher, edition,
    year, medium, chapters (list or one-per-line text).
    Returns the stored book dict.
    """
    backend = _cloud()
    if backend:
        return backend.add_book(meta, file_bytes, filename, base)
    base = Path(base) if base else books_dir()
    base.mkdir(parents=True, exist_ok=True)
    title = str(meta.get("title") or "").strip()
    if not title:
        raise ValueError("Book title is required.")
    chapters = meta.get("chapters") or []
    if isinstance(chapters, str):
        chapters = [c.strip() for c in chapters.splitlines() if c.strip()]
    if not isinstance(chapters, list) or any(not isinstance(c, str) for c in chapters):
        raise ValueError("Chapters must be a list of text names.")
    book = {
        "id": _slug("%s-%s-%s" % (meta.get("level", ""), title, "")) or
              _slug(title),
        "title": title,
        "level": str(meta.get("level", "")),
        "subject": str(meta.get("subject", "")),
        "author": str(meta.get("author", "")),
        "publisher": str(meta.get("publisher", "")),
        "edition": str(meta.get("edition", "")),
        "year": str(meta.get("year", "")),
        "medium": str(meta.get("medium", "English Medium")),
        "chapters": list(chapters),
        "source": "manual-upload" if file_bytes else "manual",
        "file": "",
        "size_bytes": 0,
        "status": "manual",
    }
    # Make the id unique.
    existing = {b.get("id") for b in read_custom_books(base)}
    stem, n = book["id"], 2
    while book["id"] in existing:
        book["id"] = "%s-%d" % (stem, n)
        n += 1
    if file_bytes:
        name = book["id"] + "-" + _safe_name(filename or "book.pdf")
        rel = Path("manual") / name
        target = base / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as handle:
            handle.write(file_bytes)
        book["file"] = rel.as_posix()
        book["filename"] = name
        book["size_bytes"] = len(file_bytes)
    items = read_custom_books(base)
    items.append(book)
    _write_json(base / CUSTOM_BOOKS_NAME, items)
    return book


def delete_book(book_id, base=None):
    """Remove a manually registered book (and its file, if manual)."""
    backend = _cloud()
    if backend:
        return backend.delete_book(book_id, base)
    base = Path(base) if base else books_dir()
    items = read_custom_books(base)
    kept, removed = [], None
    for item in items:
        if item.get("id") == book_id and removed is None:
            removed = item
        else:
            kept.append(item)
    if removed is None:
        raise KeyError(book_id)
    _write_json(base / CUSTOM_BOOKS_NAME, kept)
    if removed.get("file"):
        target = base / removed["file"]
        try:
            if target.is_file() and "manual" in target.parts:
                target.unlink()
        except OSError:
            pass
    return removed


def import_books_from_folder(source, base=None):
    """Copy every PDF under ``source`` into the books folder.

    The source's own subfolder structure is preserved, so pointing
    this at a downloaded-books folder (e.g. ``workspace/books`` with
    ``pctb/`` and ``cambridge/`` inside) fills ``books/`` in one go.
    Returns ``{"copied": n, "skipped": n}``.
    """
    source = Path(source)
    if not source.is_dir():
        raise ValueError("Folder not found: %s" % source)
    base = Path(base) if base else books_dir()
    base.mkdir(parents=True, exist_ok=True)
    copied = skipped = 0
    for path in sorted(source.rglob("*.pdf")):
        rel = path.relative_to(source)
        if rel.parts and rel.parts[0] in ("ocr-work",):
            skipped += 1
            continue
        target = base / rel
        if target.exists() and target.stat().st_size == path.stat().st_size:
            skipped += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        copied += 1
    return {"copied": copied, "skipped": skipped}


# ------------------------------------------------------------ questions

def read_custom_questions(base=None):
    backend = _cloud()
    if backend:
        return backend.read_custom_questions(base)
    base = Path(base) if base else books_dir()
    data = _read_json(base / CUSTOM_QUESTIONS_NAME, {})
    return data if isinstance(data, dict) else {}


def custom_bank_for(level, subject, base=None):
    """Manually added questions for one level+subject (bank dict)."""
    bank = read_custom_questions(base).get("%s|%s" % (level, subject))
    if not bank:
        return {"mcq": [], "short": [], "long": []}
    return {"mcq": list(bank.get("mcq", [])),
            "short": list(bank.get("short", [])),
            "long": list(bank.get("long", []))}


def add_question(level, subject, kind, payload, base=None):
    """Add one manual question. ``kind`` is mcq / short / long.

    MCQ payload: {"question", "options" (4), "answer"}.
    Short/long payload: {"question"}.
    """
    if kind not in ("mcq", "short", "long"):
        raise ValueError("Unknown question type: %r" % kind)
    backend = _cloud()
    if backend:
        return backend.add_question(level, subject, kind, payload, base)
    base = Path(base) if base else books_dir()
    data = read_custom_questions(base)
    key = "%s|%s" % (level, subject)
    bank = data.setdefault(key, {"mcq": [], "short": [], "long": []})
    if kind == "mcq":
        question = str(payload.get("question") or "").strip()
        options = [str(o).strip() for o in payload.get("options") or []]
        answer = str(payload.get("answer") or "").strip()
        if not question or len([o for o in options if o]) != 4:
            raise ValueError("An MCQ needs a question and 4 options.")
        if answer not in options:
            raise ValueError("The correct answer must be one of the "
                             "4 options.")
        entry = [question, options, answer]
    else:
        question = str(payload.get("question") or "").strip()
        if not question:
            raise ValueError("Question text is required.")
        entry = question
    bank[kind].append(entry)
    _write_json(base / CUSTOM_QUESTIONS_NAME, data)
    return entry


def add_questions_bulk(level, subject, kind, text, base=None):
    """Bulk-add manual questions from pasted text; returns the count.

    Short / long: one question per non-empty line.
    MCQ: blocks separated by a blank line — first line is the
    question, then option lines; the correct option line starts
    with ``*``, the others with ``-``.
    """
    count = 0
    if kind in ("short", "long"):
        for line in str(text).splitlines():
            if line.strip():
                add_question(level, subject, kind,
                             {"question": line.strip()}, base)
                count += 1
        return count
    if kind == "mcq":
        for block in re.split(r"\n\s*\n", str(text)):
            lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
            if not lines:
                continue
            options, answer = [], ""
            for ln in lines[1:]:
                if ln.startswith("*"):
                    options.append(ln[1:].strip())
                    answer = ln[1:].strip()
                elif ln.startswith("-"):
                    options.append(ln[1:].strip())
                else:
                    options.append(ln)
            add_question(level, subject, "mcq",
                         {"question": lines[0], "options": options,
                          "answer": answer}, base)
            count += 1
        return count
    raise ValueError("Unknown question type: %r" % kind)


def delete_question(level, subject, kind, index, base=None):
    backend = _cloud()
    if backend:
        return backend.delete_question(level, subject, kind, index, base)
    base = Path(base) if base else books_dir()
    data = read_custom_questions(base)
    key = "%s|%s" % (level, subject)
    bank = data.get(key) or {}
    items = bank.get(kind) or []
    removed = items.pop(index)
    bank[kind] = items
    data[key] = bank
    _write_json(base / CUSTOM_QUESTIONS_NAME, data)
    return removed


__all__ = [
    "books_dir", "load_catalog", "list_books", "books_summary",
    "read_custom_books", "add_book", "delete_book",
    "import_books_from_folder", "read_custom_questions",
    "custom_bank_for", "add_question", "add_questions_bulk",
    "delete_question",
]

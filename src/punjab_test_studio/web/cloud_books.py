"""Durable admin metadata in Postgres; private PDF objects in Vercel Blob."""
import json
import uuid

from vercel.blob import sync as blob
from .database import db
from ..core.books import load_catalog, _safe_name


def read_custom_books(base=None):
    return [json.loads(row['body']) for row in db().execute(
        'SELECT body FROM custom_books ORDER BY id')]


def list_books(base=None):
    catalog = [dict(item, source='catalog', present=False) for item in load_catalog()]
    return catalog + [dict(item, present=bool(item.get('file'))) for item in read_custom_books()]


def add_book(meta, file_bytes=None, filename=None, base=None):
    title = str(meta.get('title') or '').strip()
    if not title or len(title) > 300:
        raise ValueError('Book title must contain 1 to 300 characters.')
    chapters = meta.get('chapters') or []
    if isinstance(chapters, str):
        chapters = [line.strip() for line in chapters.splitlines() if line.strip()]
    if not isinstance(chapters, list) or any(not isinstance(c, str) for c in chapters):
        raise ValueError('Chapters must be a list of text names.')
    book = {key: str(meta.get(key) or '') for key in
            ('level', 'subject', 'author', 'publisher', 'edition', 'year', 'medium')}
    book.update(id=uuid.uuid4().hex, title=title, chapters=chapters,
                source='manual-upload' if file_bytes else 'manual',
                file='', size_bytes=0, status='manual')
    if file_bytes:
        if not file_bytes.startswith(b'%PDF-'):
            raise ValueError('Invalid PDF file signature.')
        if len(file_bytes) > 4 * 1024 * 1024 - 65536:
            raise ValueError('Cloud uploads must be smaller than 4 MB.')
        book['filename'] = _safe_name(filename or 'book.pdf')
        path = 'manual/' + book['id'] + '-' + book['filename']
        stored = blob.put_blob(path, file_bytes, access='private', content_type='application/pdf')
        book.update(file=stored.pathname, size_bytes=len(file_bytes))
    try:
        with db().transaction():
            db().execute('INSERT INTO custom_books(id,body) VALUES (?,?)',
                         (book['id'], json.dumps(book)))
    except Exception:
        if book['file']:
            blob.delete_blob(book['file'])
        raise
    return book


def delete_book(book_id, base=None):
    with db().transaction():
        db().lock('book:' + book_id)
        row = db().execute('SELECT body FROM custom_books WHERE id=?', (book_id,)).fetchone()
        if row is None:
            raise KeyError(book_id)
        book = json.loads(row['body'])
        if book.get('file'):
            blob.delete_blob(book['file'])
        db().execute('DELETE FROM custom_books WHERE id=?', (book_id,))
    return book


def download_book(path):
    # Only registered paths are accepted; callers cannot select arbitrary URLs.
    book = next((item for item in read_custom_books() if item.get('file') == path), None)
    if book is None or not path.startswith('manual/'):
        raise KeyError(path)
    return blob.get_blob(path, access='private').body, book['filename']


def read_custom_questions(base=None):
    result = {}
    for row in db().execute('SELECT bank_key,kind,body FROM custom_questions ORDER BY id'):
        bank = result.setdefault(row['bank_key'], {'mcq': [], 'short': [], 'long': []})
        bank[row['kind']].append(json.loads(row['body']))
    return result


def add_question(level, subject, kind, payload, base=None):
    if kind not in ('mcq', 'short', 'long'):
        raise ValueError('Unknown question type.')
    question = str(payload.get('question') or '').strip()
    if not question or len(question) > 10000:
        raise ValueError('Question text must contain 1 to 10000 characters.')
    entry = question
    if kind == 'mcq':
        options = payload.get('options') or []
        if not isinstance(options, list) or len(options) != 4:
            raise ValueError('An MCQ needs exactly four options.')
        options = [str(value).strip() for value in options]
        answer = str(payload.get('answer') or '').strip()
        if not all(options) or answer not in options:
            raise ValueError('The correct answer must be one of four non-empty options.')
        entry = [question, options, answer]
    with db().transaction():
        db().execute('INSERT INTO custom_questions(bank_key,kind,body) VALUES (?,?,?)',
                     (str(level) + '|' + str(subject), kind, json.dumps(entry)))
    return entry


def delete_question(level, subject, kind, index, base=None):
    if kind not in ('mcq', 'short', 'long') or index < 0:
        raise IndexError(index)
    key = str(level) + '|' + str(subject)
    with db().transaction():
        db().lock('questions:' + key + ':' + kind)
        row = db().execute('SELECT id,body FROM custom_questions WHERE bank_key=? AND kind=? ORDER BY id LIMIT 1 OFFSET ?',
                           (key, kind, index)).fetchone()
        if row is None:
            raise IndexError(index)
        db().execute('DELETE FROM custom_questions WHERE id=?', (row['id'],))
    return json.loads(row['body'])

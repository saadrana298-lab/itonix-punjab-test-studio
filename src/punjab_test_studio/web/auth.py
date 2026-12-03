"""Account authentication, request protection, and transactional user storage."""
import json
import hashlib
import re
import secrets
import sqlite3
import time
from datetime import timedelta
from pathlib import Path

from flask import (Blueprint, abort, current_app, g, jsonify, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

auth_bp = Blueprint('auth', __name__)


def db():
    if 'db' not in g:
        g.db = sqlite3.connect(current_app.config['DATABASE'], timeout=20)
        g.db.row_factory = sqlite3.Row
    return g.db


def csrf_token():
    if 'csrf' not in session:
        session['csrf'] = secrets.token_urlsafe(32)
    return session['csrf']


def _session_digest():
    return hashlib.sha256(session.get('sid', '').encode()).hexdigest()


def start_session(user_id):
    """Rotate the browser session and revoke its previous server record."""
    old_digest = _session_digest()
    session.clear()
    session['sid'] = secrets.token_urlsafe(32)
    session['user_id'] = user_id
    session.permanent = True
    now = time.time()
    with db():
        db().execute('DELETE FROM sessions WHERE digest=? OR expires<=?', (old_digest, now))
        db().execute('INSERT INTO sessions(digest, user_id, expires) VALUES (?, ?, ?)',
                     (_session_digest(), user_id, now + 8 * 3600))


def init_auth(app):
    directory = Path(app.config.get('DATA_DIR') or app.instance_path)
    directory.mkdir(parents=True, exist_ok=True)
    if not app.config.get('SECRET_KEY') or app.config['SECRET_KEY'] in {'dev-only-change-me', 'change-me-to-a-long-random-string'}:
        key = directory / '.session-key'
        try:
            with key.open('x', encoding='utf-8') as handle:
                handle.write(secrets.token_hex(32))
        except FileExistsError:
            pass
        app.config['SECRET_KEY'] = key.read_text().strip()
    app.config.setdefault('DATABASE', str(directory / 'studio.sqlite3'))
    app.config.setdefault('CSRF_ENABLED', True)
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
                      PERMANENT_SESSION_LIFETIME=timedelta(hours=8))
    with app.app_context():
        db().executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE, password TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS papers (
                id INTEGER PRIMARY KEY, owner INTEGER NOT NULL, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS attempts (identity TEXT NOT NULL, at REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS attempts_lookup ON attempts(identity, at);
            CREATE TABLE IF NOT EXISTS sessions (
                digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires);
        ''')
        db().commit()
        g.pop('db').close()
    app.register_blueprint(auth_bp)
    app.jinja_env.globals['csrf_token'] = csrf_token

    @app.teardown_appcontext
    def close_db(_error):
        connection = g.pop('db', None)
        if connection is not None:
            connection.close()

    @app.before_request
    def protect():
        g.user = None
        if session.get('sid'):
            g.user = db().execute('''SELECT users.id, users.name, users.email
                FROM users JOIN sessions ON users.id=sessions.user_id
                WHERE sessions.digest=? AND sessions.expires>?''',
                (_session_digest(), time.time())).fetchone()
        if session.get('user_id') and g.user is None:
            session.clear()
        endpoint = request.endpoint or ''
        public = endpoint.startswith(('auth.', 'static')) or endpoint in {
            'api.health', 'api.levels', 'api.subjects', 'api.chapters', 'api.presets'}
        if not public and not g.user:
            if request.path.startswith('/api/'):
                return jsonify(error='Sign in required.'), 401
            return redirect(url_for('auth.signin'))
        if request.method in {'POST', 'PUT', 'PATCH', 'DELETE'}:
            if app.config['CSRF_ENABLED']:
                supplied = request.headers.get('X-CSRF-Token') or request.form.get('csrf_token', '')
                if not session.get('csrf') or not secrets.compare_digest(session['csrf'].encode(), supplied.encode()):
                    abort(400, 'Your form expired. Refresh the page and try again.')
            if request.is_json and not isinstance(request.get_json(silent=True), dict):
                abort(400, 'A JSON object is required.')
        if endpoint in {'auth.signin', 'auth.signup', 'admin.login_post'} and request.method == 'POST':
            identity = request.remote_addr or 'local'
            now = time.time()
            with db():
                db().execute('DELETE FROM attempts WHERE at < ?', (now - 900,))
                count = db().execute('SELECT count(*) FROM attempts WHERE identity=?', (identity,)).fetchone()[0]
                if count >= 20:
                    return render_template('auth.html', mode='signin', error='Too many attempts. Try again in 15 minutes.'), 429
                db().execute('INSERT INTO attempts VALUES (?, ?)', (identity, now))

    @app.after_request
    def security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
        if request.endpoint != 'static':
            response.headers['Cache-Control'] = 'no-store'
        if app.config.get('SESSION_COOKIE_SECURE'):
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        return response


@auth_bp.route('/signup', methods=['GET', 'POST'])
def signup():
    error = None
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        if not 2 <= len(name) <= 80:
            error = 'Enter a name between 2 and 80 characters.'
        elif len(email) > 254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
            error = 'Enter a valid email address.'
        elif not 12 <= len(password) <= 128:
            error = 'Use a password with 12 to 128 characters.'
        elif password != request.form.get('confirm_password'):
            error = 'Passwords do not match.'
        else:
            try:
                with db():
                    row = db().execute('INSERT INTO users(name,email,password) VALUES (?,?,?)',
                                       (name, email, generate_password_hash(password)))
                start_session(row.lastrowid)
                return redirect(url_for('web.index'))
            except sqlite3.IntegrityError:
                error = 'Unable to create an account with these details. Try signing in.'
    return render_template('auth.html', mode='signup', error=error), (400 if error else 200)


@auth_bp.route('/signin', methods=['GET', 'POST'])
def signin():
    error = None
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        user = db().execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
        # A real hash check on unknown emails limits timing-based account discovery.
        if 'DUMMY_PASSWORD_HASH' not in current_app.config:
            current_app.config['DUMMY_PASSWORD_HASH'] = generate_password_hash(secrets.token_hex(16))
        fallback = current_app.config['DUMMY_PASSWORD_HASH']
        valid = check_password_hash(user['password'] if user else fallback, password[:128])
        if user and valid and len(password) <= 128:
            start_session(user['id'])
            return redirect(url_for('web.index'))
        error = 'Email or password is incorrect.'
    return render_template('auth.html', mode='signin', error=error), (401 if error else 200)


@auth_bp.post('/signout')
def signout():
    with db():
        db().execute('DELETE FROM sessions WHERE digest=?', (_session_digest(),))
    session.clear()
    return redirect(url_for('auth.signin'))


def read_saved(_path=None):
    rows = db().execute('SELECT body FROM papers WHERE owner=? ORDER BY id', (g.user['id'],))
    return [json.loads(row['body']) for row in rows]


def save_test(paper, _path=None):
    with db():
        db().execute('INSERT INTO papers(owner,body) VALUES (?,?)', (g.user['id'], json.dumps(paper)))
    return paper


def delete_saved(index, _path=None):
    if index < 0:
        raise IndexError(index)
    with db():
        row = db().execute('SELECT id,body FROM papers WHERE owner=? ORDER BY id LIMIT 1 OFFSET ?',
                           (g.user['id'], index)).fetchone()
        if row is None:
            raise IndexError(index)
        db().execute('DELETE FROM papers WHERE id=? AND owner=?', (row['id'], g.user['id']))
    return json.loads(row['body'])

"""Account authentication, verification, recovery, workspace context, and CSRF."""
import hashlib
import json
import re
import secrets
import time
from datetime import timedelta
from pathlib import Path

from flask import (Blueprint, abort, current_app, g, jsonify, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from .audit import client_ip, record_audit_event
from .database import INTEGRITY_ERRORS, db, migrate
from .institutes import get_active_membership, list_user_memberships
from .mailer import build_app_url, is_dev_outbox_allowed, send_email
from .permissions import (
    INSTITUTE_ROLE_COORDINATOR,
    INSTITUTE_ROLE_OWNER,
    ROLE_LABELS,
    ROLE_SUPER_ADMIN,
    ROLE_USER,
    is_platform_admin,
)
from .time_utils import format_display_time, utc_now
from .tokens import (
    PURPOSE_ADMIN_INVITE,
    PURPOSE_EMAIL_VERIFY,
    PURPOSE_INSTITUTE_INVITE,
    PURPOSE_PASSWORD_RESET,
    consume_token,
    inspect_token,
    issue_token,
)

auth_bp = Blueprint('auth', __name__)

_EMAIL_RE = re.compile(r'[^\s@]+@[^\s@]+\.[^\s@]+')


def csrf_token():
    if 'csrf' not in session:
        session['csrf'] = secrets.token_urlsafe(32)
    return session['csrf']


def _session_digest():
    return hashlib.sha256(session.get('sid', '').encode()).hexdigest()


def start_session(user_id, *, active_institute_id=None):
    """Rotate the browser session and revoke its previous server record."""
    old_digest = _session_digest()
    session.clear()
    session['sid'] = secrets.token_urlsafe(32)
    session['user_id'] = user_id
    session.permanent = True
    now_epoch = time.time()
    now_dt = utc_now()
    with db().transaction():
        db().execute('DELETE FROM sessions WHERE digest=? OR expires<=?', (old_digest, now_epoch))
        db().execute(
            'INSERT INTO sessions(digest, user_id, expires, created_at, active_institute_id) '
            'VALUES (?, ?, ?, ?, ?)',
            (_session_digest(), user_id, now_epoch + 8 * 3600, db().ts(now_dt), active_institute_id),
        )


def revoke_all_user_sessions(user_id: int, connection=None):
    """Immediately invalidate every active session belonging to ``user_id``."""
    conn = connection or db()
    if connection is not None:
        conn.execute('DELETE FROM sessions WHERE user_id=?', (user_id,))
    else:
        with conn.transaction():
            conn.execute('DELETE FROM sessions WHERE user_id=?', (user_id,))


def _check_rate_limit(bucket: str, key: str, limit: int = 20, window_seconds: int = 900) -> bool:
    """Return True if request is allowed, False if rate-limited."""
    identity = f'{bucket}:{key}'[:200]
    now = time.time()
    with db().transaction():
        db().lock('auth-attempts:' + identity)
        db().execute('DELETE FROM attempts WHERE identity=? AND at < ?', (identity, now - window_seconds))
        count = db().execute('SELECT count(*) AS total FROM attempts WHERE identity=?', (identity,)).fetchone()['total']
        if count >= limit:
            return False
        db().execute('INSERT INTO attempts(identity, at) VALUES (?, ?)', (identity, now))
    return True


def _send_verification_email(user_id: int, email: str, name: str, *, connection=None):
    raw_token = issue_token(user_id, PURPOSE_EMAIL_VERIFY, connection=connection)
    verify_url = build_app_url(f'/verify-email/{raw_token}')
    send_email(
        to_email=email,
        subject='Verify your email — ITONIX Test Studio',
        text_body=(
            f'Hello {name},\n\n'
            f'Please verify your email address for ITONIX Test Studio using this link (valid for 24 hours):\n'
            f'{verify_url}\n'
        ),
        category='email_verify',
        dev_link=verify_url,
    )


def init_auth(app):
    cloud = bool(app.config.get('DATABASE_URL'))
    if app.config.get('VERCEL') and not cloud:
        raise RuntimeError('Vercel requires a durable DATABASE_URL.')
    if app.config.get('CLOUD_STORAGE') and not cloud:
        raise RuntimeError('Cloud storage requires PostgreSQL for durable metadata.')
    if app.config.get('VERCEL') and (app.config.get('MAIL_PROVIDER') or '').lower() == 'dev_outbox':
        raise RuntimeError('dev_outbox mail provider cannot be enabled on Vercel.')
    if cloud:
        if len(app.config.get('SECRET_KEY') or '') < 32:
            raise RuntimeError('A stable SECRET_KEY of at least 32 characters is required.')
    else:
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
    if not cloud:
        with app.app_context():
            migrate(db())
            g.pop('db').close()
    app.register_blueprint(auth_bp)
    app.jinja_env.globals['csrf_token'] = csrf_token
    app.jinja_env.globals['is_platform_admin'] = is_platform_admin
    app.jinja_env.globals['role_labels'] = ROLE_LABELS
    app.jinja_env.globals['is_dev_outbox_allowed'] = is_dev_outbox_allowed
    app.jinja_env.globals['format_display_time'] = format_display_time

    @app.teardown_appcontext
    def close_db(_error):
        connection = g.pop('db', None)
        if connection is not None:
            connection.close()

    @app.before_request
    def protect():
        g.user = None
        g.memberships = []
        g.workspace = {'mode': 'personal', 'institute': None, 'role': None}

        if session.get('sid'):
            row = db().execute(
                '''SELECT users.id, users.name, users.email, users.status,
                          users.platform_role, users.email_verified_at,
                          users.created_at, users.free_cycle_anchor_at,
                          users.timezone, sessions.active_institute_id
                   FROM users JOIN sessions ON users.id=sessions.user_id
                   WHERE sessions.digest=? AND sessions.expires>? AND sessions.revoked_at IS NULL''',
                (_session_digest(), time.time()),
            ).fetchone()
            if row is not None and row['status'] == 'active':
                g.user = row
                g.memberships = list_user_memberships(row['id'])
                active_inst_id = row['active_institute_id']
                if active_inst_id is not None:
                    matched = next((m for m in g.memberships if m['institute_id'] == active_inst_id), None)
                    if matched is not None:
                        g.workspace = {
                            'mode': 'institute',
                            'institute': matched,
                            'role': matched['role'],
                        }
                    else:
                        # Membership revoked or institute suspended — safely revert to personal.
                        with db().transaction():
                            db().execute(
                                'UPDATE sessions SET active_institute_id=NULL WHERE digest=?',
                                (_session_digest(),),
                            )
            elif row is not None and row['status'] != 'active':
                revoke_all_user_sessions(row['id'])
                session.clear()

        if session.get('user_id') and g.user is None:
            session.clear()

        endpoint = request.endpoint or ''
        public = endpoint.startswith(('auth.', 'static')) or endpoint in {
            'web.index', 'api.health', 'api.levels', 'api.subjects', 'api.chapters', 'api.presets'}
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

        if endpoint in {'auth.signin', 'auth.signup'} and request.method == 'POST':
            if not _check_rate_limit('auth', client_ip(), limit=20, window_seconds=900):
                return _auth_error('signin', 'Too many attempts. Try again in 15 minutes.', 429)
        elif endpoint in {'auth.forgot_password', 'auth.reset_password', 'auth.accept_invite'} and request.method == 'POST':
            if not _check_rate_limit('recovery', client_ip(), limit=15, window_seconds=900):
                abort(429, 'Too many attempts. Please wait 15 minutes before trying again.')

    @app.after_request
    def security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "script-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
        )
        if request.endpoint != 'static':
            response.headers['Cache-Control'] = 'no-store'
        if app.config.get('SESSION_COOKIE_SECURE'):
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        return response


# ------------------------------------------------------- Auth endpoints

@auth_bp.get('/api/v1/auth/session')
def session_status():
    return jsonify(authenticated='user_id' in session, csrf_token=csrf_token())


def _auth_error(mode, error, status, **context):
    if request.path.startswith('/api/'):
        return jsonify(error=error), status
    return render_template('auth.html', mode=mode, error=error, **context), status


def _auth_fields():
    if not request.path.startswith('/api/'):
        return request.form
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or any(not isinstance(v, str) or '\x00' in v for v in body.values()):
        abort(400, 'Provide a JSON object with text fields.')
    return body


@auth_bp.post('/api/v1/auth/signup')
@auth_bp.route('/signup', methods=['GET', 'POST'])
def signup():
    error = None
    if request.method == 'POST':
        fields = _auth_fields()
        name = fields.get('name', '').strip()
        email = fields.get('email', '').strip().lower()
        password = fields.get('password', '')
        if not 2 <= len(name) <= 80:
            error = 'Enter a name between 2 and 80 characters.'
        elif len(email) > 254 or not _EMAIL_RE.fullmatch(email):
            error = 'Enter a valid email address.'
        elif not 12 <= len(password) <= 128:
            error = 'Use a password with 12 to 128 characters.'
        elif password != fields.get('confirm_password'):
            error = 'Passwords do not match.'
        else:
            now = utc_now()
            bootstrap_email = (current_app.config.get('BOOTSTRAP_ADMIN_EMAIL') or '').strip().lower()
            try:
                with db().transaction():
                    assigned_role = ROLE_USER
                    if bootstrap_email and email == bootstrap_email:
                        db().lock('platform-admins')
                        active_supers = db().execute(
                            "SELECT count(*) AS total FROM users "
                            "WHERE platform_role='super_admin' AND status='active'"
                        ).fetchone()['total']
                        if active_supers == 0:
                            assigned_role = ROLE_SUPER_ADMIN
                    row = db().execute(
                        'INSERT INTO users(name, email, password, created_at, free_cycle_anchor_at, status, platform_role, timezone) '
                        'VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING id',
                        (name, email, generate_password_hash(password),
                         db().ts(now), db().ts(now), 'active', assigned_role, 'Asia/Karachi'),
                    ).fetchone()
                    new_user_id = row['id']
                    if assigned_role == ROLE_SUPER_ADMIN:
                        record_audit_event(
                            action='admin.bootstrap_super_admin',
                            target_type='user',
                            target_id=new_user_id,
                            actor_user_id=new_user_id,
                            reason='Initial super_admin bootstrap via PTS_BOOTSTRAP_ADMIN_EMAIL',
                            metadata={'role': ROLE_SUPER_ADMIN},
                            connection=db(),
                        )
                    _send_verification_email(new_user_id, email, name, connection=db())
                start_session(new_user_id)
                if request.path.startswith('/api/'):
                    return session_status(), 201
                return redirect(url_for('web.index'))
            except INTEGRITY_ERRORS:
                error = 'Unable to create an account with these details. Try signing in.'
    return _auth_error('signup', error, 400 if error else 200)


@auth_bp.post('/api/v1/auth/signin')
@auth_bp.route('/signin', methods=['GET', 'POST'])
def signin():
    error = None
    notice = request.args.get('notice')
    if request.method == 'POST':
        fields = _auth_fields()
        email = fields.get('email', '').strip().lower()
        password = fields.get('password', '')
        user = db().execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
        # A real hash check on unknown emails limits timing-based account discovery.
        if 'DUMMY_PASSWORD_HASH' not in current_app.config:
            current_app.config['DUMMY_PASSWORD_HASH'] = generate_password_hash(secrets.token_hex(16))
        fallback = current_app.config['DUMMY_PASSWORD_HASH']
        valid = check_password_hash(user['password'] if user else fallback, password[:128])
        if user and valid and len(password) <= 128:
            if user['status'] == 'suspended':
                error = 'This account is currently suspended. Contact your administrator.'
                return _auth_error('signin', error, 403)
            if user['status'] != 'active':
                error = 'Complete your invitation setup link before signing in.'
                return _auth_error('signin', error, 403)
            start_session(user['id'])
            if request.path.startswith('/api/'):
                return session_status()
            return redirect(url_for('web.index'))
        error = 'Email or password is incorrect.'
    return _auth_error('signin', error, 401 if error else 200, notice=notice)


@auth_bp.post('/api/v1/auth/signout')
@auth_bp.post('/signout')
def signout():
    with db().transaction():
        db().execute('DELETE FROM sessions WHERE digest=?', (_session_digest(),))
    session.clear()
    if request.path.startswith('/api/'):
        return '', 204
    return redirect(url_for('auth.signin'))


# ----------------------------------------- Email verification & recovery

@auth_bp.route('/verify-email/<token_value>', methods=['GET', 'POST'])
def verify_email(token_value):
    if request.method == 'GET':
        info = inspect_token(token_value, PURPOSE_EMAIL_VERIFY)
        if info is None:
            return render_template('auth_flow.html', flow='verify_invalid'), 400
        return render_template('auth_flow.html', flow='verify_confirm', token_value=token_value)

    with db().transaction():
        consumed = consume_token(token_value, PURPOSE_EMAIL_VERIFY, connection=db())
        if consumed is None:
            return render_template('auth_flow.html', flow='verify_invalid'), 400
        now = utc_now()
        db().execute(
            'UPDATE users SET email_verified_at=? WHERE id=?',
            (db().ts(now), consumed['user_id']),
        )
        record_audit_event(
            action='auth.email_verified',
            target_type='user',
            target_id=consumed['user_id'],
            actor_user_id=consumed['user_id'],
            connection=db(),
        )
    return render_template('auth_flow.html', flow='verify_done')


@auth_bp.post('/resend-verification')
def resend_verification():
    if not g.user:
        return redirect(url_for('auth.signin'))
    if not _check_rate_limit('resend-verify', str(g.user['id']), limit=5, window_seconds=900):
        abort(429, 'Please wait a few minutes before requesting another verification email.')
    if g.user['email_verified_at'] is None:
        _send_verification_email(g.user['id'], g.user['email'], g.user['name'])
    return redirect(url_for('web.index', notice='Verification link sent.'))


@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    sent = False
    error = None
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        if len(email) > 254 or not _EMAIL_RE.fullmatch(email):
            error = 'Enter a valid email address.'
        else:
            # Always render the same confirmation to prevent account enumeration.
            sent = True
            if _check_rate_limit('reset-email', email, limit=5, window_seconds=900):
                user = db().execute(
                    'SELECT id, name, email, status FROM users WHERE email=?', (email,)
                ).fetchone()
                if user is not None and user['status'] == 'active':
                    raw_token = issue_token(user['id'], PURPOSE_PASSWORD_RESET)
                    reset_url = build_app_url(f'/reset-password/{raw_token}')
                    send_email(
                        to_email=user['email'],
                        subject='Reset your password — ITONIX Test Studio',
                        text_body=(
                            f"Hello {user['name']},\n\n"
                            f"Use this single-use link (valid for 30 minutes) to set a new password:\n"
                            f"{reset_url}\n\n"
                            f"If you did not request this, you can safely ignore this message.\n"
                        ),
                        category='password_reset',
                        dev_link=reset_url,
                    )
                    record_audit_event(
                        action='auth.password_reset_requested',
                        target_type='user',
                        target_id=user['id'],
                        actor_user_id=user['id'],
                    )
    return render_template('auth_flow.html', flow='forgot', sent=sent, error=error), (400 if error else 200)


@auth_bp.route('/reset-password/<token_value>', methods=['GET', 'POST'])
def reset_password(token_value):
    info = inspect_token(token_value, PURPOSE_PASSWORD_RESET)
    if info is None:
        return render_template('auth_flow.html', flow='reset_invalid'), 400

    error = None
    if request.method == 'POST':
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')
        if not 12 <= len(password) <= 128:
            error = 'Use a password with 12 to 128 characters.'
        elif password != confirm:
            error = 'Passwords do not match.'
        else:
            with db().transaction():
                consumed = consume_token(token_value, PURPOSE_PASSWORD_RESET, connection=db())
                if consumed is None:
                    return render_template('auth_flow.html', flow='reset_invalid'), 400
                now = utc_now()
                db().execute(
                    'UPDATE users SET password=?, password_changed_at=? WHERE id=?',
                    (generate_password_hash(password), db().ts(now), consumed['user_id']),
                )
                revoke_all_user_sessions(consumed['user_id'], connection=db())
                record_audit_event(
                    action='auth.password_reset_completed',
                    target_type='user',
                    target_id=consumed['user_id'],
                    actor_user_id=consumed['user_id'],
                    reason='Self-service password recovery',
                    connection=db(),
                )
            session.clear()
            return redirect(url_for('auth.signin', notice='Password updated. Please sign in with your new password.'))

    return render_template('auth_flow.html', flow='reset_form', token_value=token_value, error=error), (400 if error else 200)


@auth_bp.route('/accept-invite/<token_value>', methods=['GET', 'POST'])
def accept_invite(token_value):
    info = inspect_token(token_value, (PURPOSE_ADMIN_INVITE, PURPOSE_INSTITUTE_INVITE))
    if info is None:
        return render_template('auth_flow.html', flow='invite_invalid'), 400
    target_user = db().execute(
        'SELECT id, name, email, status, platform_role FROM users WHERE id=?', (info['user_id'],)
    ).fetchone()
    if target_user is None or target_user['status'] == 'suspended':
        return render_template('auth_flow.html', flow='invite_invalid'), 400

    needs_password = target_user['status'] == 'invited'
    error = None

    if request.method == 'POST':
        if not needs_password:
            # Existing active user must confirm identity by being signed in as that exact user.
            if not g.user or g.user['id'] != target_user['id']:
                error = 'Please sign in as the invited email address to accept this invitation.'
                return render_template(
                    'auth_flow.html', flow='invite_form', token_value=token_value,
                    invited_user=target_user, invite_info=info, needs_password=needs_password, error=error
                ), 403
        else:
            name = request.form.get('name', '').strip()
            password = request.form.get('password', '')
            confirm = request.form.get('confirm_password', '')
            if not 2 <= len(name) <= 80:
                error = 'Enter a name between 2 and 80 characters.'
            elif not 12 <= len(password) <= 128:
                error = 'Use a password with 12 to 128 characters.'
            elif password != confirm:
                error = 'Passwords do not match.'

        if error is None:
            now = utc_now()
            invalid_invite = False
            with db().transaction():
                if info['purpose'] == PURPOSE_INSTITUTE_INVITE:
                    inst_id_check = info['payload'].get('institute_id')
                    m_check = db().execute(
                        "SELECT m.id FROM institute_members m "
                        "JOIN institutes i ON i.id = m.institute_id "
                        "WHERE m.institute_id=? AND m.user_id=? AND m.status='invited' AND i.status='active'",
                        (inst_id_check, target_user['id']),
                    ).fetchone()
                    if m_check is None:
                        invalid_invite = True
                if not invalid_invite:
                    consumed = consume_token(
                        token_value, (PURPOSE_ADMIN_INVITE, PURPOSE_INSTITUTE_INVITE), connection=db()
                    )
                    if consumed is None:
                        invalid_invite = True
                if not invalid_invite:
                    if needs_password:
                        db().execute(
                            "UPDATE users SET name=?, password=?, status='active', email_verified_at=COALESCE(email_verified_at, ?), password_changed_at=? WHERE id=?",
                            (name, generate_password_hash(password), db().ts(now), db().ts(now), target_user['id']),
                        )
                    else:
                        db().execute(
                            "UPDATE users SET email_verified_at=COALESCE(email_verified_at, ?) WHERE id=?",
                            (db().ts(now), target_user['id']),
                        )
                    if consumed['purpose'] == PURPOSE_INSTITUTE_INVITE:
                        inst_id = consumed['payload'].get('institute_id')
                        if inst_id:
                            db().execute(
                                "UPDATE institute_members SET status='active', joined_at=COALESCE(joined_at, ?), updated_at=? "
                                "WHERE institute_id=? AND user_id=? AND status='invited'",
                                (db().ts(now), db().ts(now), inst_id, target_user['id']),
                            )
                            record_audit_event(
                                action='institute.invite_accepted',
                                target_type='user',
                                target_id=target_user['id'],
                                actor_user_id=target_user['id'],
                                institute_id=inst_id,
                                connection=db(),
                            )
                    else:
                        record_audit_event(
                            action='admin.invite_accepted',
                            target_type='user',
                            target_id=target_user['id'],
                            actor_user_id=target_user['id'],
                            metadata={'platform_role': target_user['platform_role']},
                            connection=db(),
                        )
            if invalid_invite:
                return render_template('auth_flow.html', flow='invite_invalid'), 400
            start_session(target_user['id'])
            return redirect(url_for('web.index', notice='Invitation accepted. Welcome to ITONIX Test Studio.'))

    return render_template(
        'auth_flow.html', flow='invite_form', token_value=token_value,
        invited_user=target_user, invite_info=info, needs_password=needs_password, error=error
    ), (400 if error else 200)


@auth_bp.get('/dev/outbox')
def dev_outbox():
    """Explicit development-only preview of outbound emails (strictly 404 in prod/Vercel)."""
    if not is_dev_outbox_allowed():
        abort(404)
    messages = list(reversed(current_app.extensions.get('dev_mail_outbox', [])))
    return render_template('auth_flow.html', flow='dev_outbox', messages=messages)


# --------------------------------------------------- Workspace switching

@auth_bp.post('/workspace/switch')
def switch_workspace():
    if not g.user:
        return redirect(url_for('auth.signin'))
    target = (request.form.get('workspace') or 'personal').strip()
    if target == 'personal':
        with db().transaction():
            db().execute('UPDATE sessions SET active_institute_id=NULL WHERE digest=?', (_session_digest(),))
        return redirect(url_for('web.index'))
    try:
        inst_id = int(target)
    except ValueError:
        abort(400, 'Invalid workspace selection.')
    if get_active_membership(g.user['id'], inst_id) is None:
        abort(403, 'You do not have active access to that institute.')
    with db().transaction():
        db().execute('UPDATE sessions SET active_institute_id=? WHERE digest=?', (inst_id, _session_digest()))
    return redirect(url_for('web.index'))


# ----------------------------------------- Tenant-isolated paper storage

def _active_institute_id():
    ws = getattr(g, 'workspace', None) or {}
    inst = ws.get('institute')
    return inst['institute_id'] if inst else None


def read_saved(_path=None, *, institute_id='__active__'):
    inst_id = _active_institute_id() if institute_id == '__active__' else institute_id
    if inst_id is None:
        rows = db().execute(
            'SELECT body FROM papers WHERE owner=? AND institute_id IS NULL ORDER BY id',
            (g.user['id'],),
        )
    else:
        if get_active_membership(g.user['id'], inst_id) is None:
            abort(403, 'Institute access denied.')
        rows = db().execute(
            'SELECT body FROM papers WHERE institute_id=? ORDER BY id',
            (inst_id,),
        )
    return [json.loads(row['body']) for row in rows]


def save_test(paper, _path=None, *, institute_id='__active__'):
    inst_id = _active_institute_id() if institute_id == '__active__' else institute_id
    if inst_id is not None and get_active_membership(g.user['id'], inst_id) is None:
        abort(403, 'Institute access denied.')
    with db().transaction():
        db().execute(
            'INSERT INTO papers(owner, body, institute_id) VALUES (?, ?, ?)',
            (g.user['id'], json.dumps(paper), inst_id),
        )
    return paper


def delete_saved(index, _path=None, *, institute_id='__active__'):
    if index < 0:
        raise IndexError(index)
    inst_id = _active_institute_id() if institute_id == '__active__' else institute_id
    with db().transaction():
        if inst_id is None:
            row = db().execute(
                'SELECT id, owner, body FROM papers WHERE owner=? AND institute_id IS NULL ORDER BY id LIMIT 1 OFFSET ?',
                (g.user['id'], index),
            ).fetchone()
            if row is None:
                raise IndexError(index)
            db().execute('DELETE FROM papers WHERE id=? AND owner=? AND institute_id IS NULL',
                         (row['id'], g.user['id']))
        else:
            membership = get_active_membership(g.user['id'], inst_id)
            if membership is None:
                abort(403, 'Institute access denied.')
            row = db().execute(
                'SELECT id, owner, body FROM papers WHERE institute_id=? ORDER BY id LIMIT 1 OFFSET ?',
                (inst_id, index),
            ).fetchone()
            if row is None:
                raise IndexError(index)
            can_delete = (row['owner'] == g.user['id']) or (
                membership['role'] in (INSTITUTE_ROLE_OWNER, INSTITUTE_ROLE_COORDINATOR)
            )
            if not can_delete:
                abort(403, 'Only the paper creator or an institute coordinator/owner can delete this paper.')
            db().execute('DELETE FROM papers WHERE id=? AND institute_id=?', (row['id'], inst_id))
    return json.loads(row['body'])

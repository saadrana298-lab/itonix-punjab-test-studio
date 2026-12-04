"""Security regressions use real authentication and enabled CSRF checks."""
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from flask.testing import FlaskClient


def token(client, path='/signin'):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)


def register(client, email='one@example.test'):
    csrf = token(client, '/signup')
    response = client.post('/signup', data={'name': 'Teacher', 'email': email,
        'password': 'Secure-test-password-123', 'confirm_password': 'Secure-test-password-123',
        'csrf_token': csrf})
    assert response.status_code == 302
    return token(client, '/')


@pytest.fixture
def raw(app):
    return FlaskClient(app)


def test_auth_required_and_csrf(raw):
    assert raw.get('/').location.endswith('/signin')
    assert raw.get('/api/v1/saved').status_code == 401
    assert raw.post('/signup', data={'name': 'x'}).status_code == 400
    csrf = register(raw)
    assert raw.post('/generate').status_code == 400
    assert raw.post('/generate', data={'csrf_token': csrf}).status_code == 302
    assert raw.get('/signout').status_code == 405
    assert raw.post('/signout', data={'csrf_token': csrf}).status_code == 302
    assert raw.get('/api/v1/saved').status_code == 401


def test_signin_password_hashes_duplicate_and_session_rotation(raw, app):
    first = token(raw, '/signup')
    csrf = register(raw)
    assert first != csrf
    connection = sqlite3.connect(app.config['DATABASE'])
    password_hash = connection.execute('SELECT password FROM users').fetchone()[0]
    connection.close()
    assert password_hash.startswith('scrypt:')
    assert 'Secure-test-password-123' not in password_hash
    raw.post('/signout', data={'csrf_token': csrf})
    csrf = token(raw)
    assert raw.post('/signin', data={'csrf_token': csrf, 'email': 'one@example.test', 'password': 'wrong'}).status_code == 401
    response = raw.post('/signin', data={'csrf_token': csrf, 'email': 'ONE@example.test', 'password': 'Secure-test-password-123'})
    assert response.status_code == 302
    assert 'HttpOnly' in response.headers['Set-Cookie']
    assert 'SameSite=Lax' in response.headers['Set-Cookie']


def test_cross_user_papers_keys_and_library(raw, app):
    csrf = register(raw)
    paper_url = raw.post('/generate', data={'csrf_token': csrf}).location
    assert raw.get(paper_url).status_code == 200  # populate cache
    assert raw.post(paper_url + '/save', data={'csrf_token': csrf}).status_code == 302
    other = FlaskClient(app)
    csrf2 = register(other, 'two@example.test')
    for suffix in ('', '/paper.txt', '/key.txt'):
        assert other.get(paper_url + suffix).status_code == 404
    assert other.post(paper_url + '/save', data={'csrf_token': csrf2}).status_code == 404
    assert other.get('/api/v1/saved').json == {'saved': []}
    assert other.delete('/api/v1/saved/0', headers={'X-CSRF-Token': csrf2}).status_code == 404
    assert len(raw.get('/api/v1/saved').json['saved']) == 1
    saved_url = raw.get('/saved/0/open').location
    assert raw.get(saved_url).status_code == 200
    assert other.get(saved_url).status_code == 404


@pytest.mark.parametrize('body', [[], ['x'], {'chapters': 'abc'}, {'chapters': [{}]},
    {'chapters': ['invented']}, {'mcq_count': 1.2}, {'mcq_count': True},
    {'time_allowed': 999999}, {'school': 'x' * 161}, {'long_marks': 999999}])
def test_malformed_input_is_400(raw, body):
    csrf = register(raw)
    assert raw.post('/api/v1/papers', json=body, headers={'X-CSRF-Token': csrf}).status_code == 400


def test_xss_headers_and_key_not_in_student_html(raw):
    csrf = register(raw)
    url = raw.post('/generate', data={'csrf_token': csrf, 'school': '<script>alert(1)</script>'}).location
    response = raw.get(url)
    assert '<script>alert(1)</script>' not in response.text
    assert '&lt;SCRIPT&gt;' in response.text
    assert 'ANSWER KEY —' not in response.text
    assert response.headers['X-Frame-Options'] == 'DENY'
    assert "script-src 'self'" in response.headers['Content-Security-Policy']
    assert response.headers['Cache-Control'] == 'no-store'


def test_admin_fail_closed_and_no_header_bypass(raw, app):
    csrf = register(raw)
    app.config['ADMIN_PASSWORD'] = ''
    disabled = raw.get('/admin/login')
    assert disabled.status_code == 403
    assert 'Admin is not enabled yet' in disabled.text
    assert raw.post('/admin/login', data={'csrf_token': csrf, 'password': ''}).status_code == 403
    assert raw.get('/api/v1/admin/summary').status_code == 403
    app.config['ADMIN_PASSWORD'] = 'secret'
    assert raw.get('/api/v1/admin/summary', headers={'X-Admin-Password': 'secret'}).status_code == 401


def test_admin_unlock_rotates_session_and_rejects_wrong_password(raw, app):
    csrf = register(raw)
    old_cookie = raw.get_cookie('session').value
    assert raw.get('/admin/').location.endswith('/admin/login')
    assert raw.post('/admin/login', data={'csrf_token': csrf, 'password': 'wrong'}).status_code == 401
    assert raw.get('/api/v1/admin/summary').status_code == 401
    result = raw.post('/admin/login', data={'csrf_token': csrf, 'password': app.config['ADMIN_PASSWORD']})
    assert result.location.endswith('/admin/')
    assert raw.get('/api/v1/admin/summary').status_code == 200
    assert raw.get('/admin/login').location.endswith('/admin/')
    replay = FlaskClient(app)
    replay.set_cookie('session', old_cookie)
    assert replay.get('/api/v1/admin/summary').status_code == 401


def test_admin_lock_revokes_elevated_cookie_but_keeps_teacher_signed_in(raw, app):
    csrf = register(raw)
    raw.post('/admin/login', data={'csrf_token': csrf, 'password': app.config['ADMIN_PASSWORD']})
    csrf = token(raw, '/admin/')
    elevated_cookie = raw.get_cookie('session').value
    assert raw.post('/admin/lock').status_code == 400
    assert raw.get('/admin/lock').status_code == 405
    assert raw.get('/api/v1/admin/summary').status_code == 200
    response = raw.post('/admin/lock', data={'csrf_token': csrf})
    assert response.location.endswith('/admin/login')
    assert raw.get('/').status_code == 200
    assert raw.get('/api/v1/admin/summary').status_code == 401
    assert raw.get('/admin/books').location.endswith('/admin/login')
    replay = FlaskClient(app)
    replay.set_cookie('session', elevated_cookie)
    assert replay.get('/api/v1/admin/summary').status_code == 401
    assert replay.get('/admin/').location.endswith('/signin')


def test_admin_lock_does_not_lock_other_device(raw, app):
    csrf = register(raw)
    raw.post('/admin/login', data={'csrf_token': csrf, 'password': app.config['ADMIN_PASSWORD']})
    second = FlaskClient(app)
    second.post('/signin', data={'csrf_token': token(second), 'email': 'one@example.test',
        'password': 'Secure-test-password-123'})
    second.post('/admin/login', data={'csrf_token': token(second, '/admin/login'),
        'password': app.config['ADMIN_PASSWORD']})
    raw.post('/admin/lock', data={'csrf_token': token(raw, '/admin/')})
    assert raw.get('/api/v1/admin/summary').status_code == 401
    assert second.get('/api/v1/admin/summary').status_code == 200


def test_auth_throttle(raw):
    csrf = token(raw)
    for _ in range(20):
        assert raw.post('/signin', data={'csrf_token': csrf, 'email': 'nobody@example.test', 'password': 'wrong'}).status_code == 401
    assert raw.post('/signin', data={'csrf_token': csrf}).status_code == 429


def test_unicode_csrf_is_rejected_without_crash(raw):
    register(raw)
    assert raw.post('/generate', data={'csrf_token': 'غلط'}).status_code == 400


def test_admin_upload_signature_and_path_traversal(client):
    import io
    response = client.post('/api/v1/admin/books/upload', data={
        'pdf': (io.BytesIO(b'<script>bad</script>'), 'fake.pdf')})
    assert response.status_code == 400
    assert client.get('/admin/books/file/../../.env').status_code == 404


def test_duplicate_signup_and_weak_password(raw):
    csrf = register(raw)
    raw.post('/signout', data={'csrf_token': csrf})
    csrf = token(raw, '/signup')
    body = {'name': 'Teacher', 'email': 'one@example.test', 'csrf_token': csrf,
        'password': 'Secure-test-password-123', 'confirm_password': 'Secure-test-password-123'}
    assert raw.post('/signup', data=body).status_code == 400
    body.update(email='new@example.test', password='weak', confirm_password='weak')
    assert raw.post('/signup', data=body).status_code == 400


def test_concurrent_saves_are_not_lost(app):
    from punjab_test_studio.web.auth import save_test, read_saved
    from flask import g
    def save(i):
        with app.app_context():
            g.user = {'id': 123}
            save_test({'number': i})
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(save, range(40)))
    with app.app_context():
        g.user = {'id': 123}
        assert len(read_saved()) == 40


def test_signed_out_cookie_cannot_be_replayed(raw, app):
    csrf = register(raw)
    copied_cookie = raw.get_cookie('session').value
    assert raw.post('/signout', data={'csrf_token': csrf}).status_code == 302
    attacker = FlaskClient(app)
    attacker.set_cookie('session', copied_cookie)
    assert attacker.get('/api/v1/saved').status_code == 401
    assert attacker.post('/generate', data={'csrf_token': csrf}).location.endswith('/signin')


def test_server_session_expiry_cannot_be_extended_by_cookie(raw, app):
    register(raw)
    with sqlite3.connect(app.config['DATABASE']) as connection:
        connection.execute('UPDATE sessions SET expires=0')
    assert raw.get('/api/v1/saved').status_code == 401


def test_signing_in_rotates_and_revokes_previous_session(raw, app):
    csrf = register(raw)
    previous_cookie = raw.get_cookie('session').value
    assert raw.post('/signin', data={'csrf_token': csrf, 'email': 'one@example.test',
        'password': 'Secure-test-password-123'}).status_code == 302
    assert raw.get('/api/v1/saved').status_code == 200
    stale = FlaskClient(app)
    stale.set_cookie('session', previous_cookie)
    assert stale.get('/api/v1/saved').status_code == 401


def test_signout_does_not_revoke_another_device(raw, app):
    csrf = register(raw)
    other = FlaskClient(app)
    assert other.post('/signin', data={'csrf_token': token(other),
        'email': 'one@example.test', 'password': 'Secure-test-password-123'}).status_code == 302
    raw.post('/signout', data={'csrf_token': csrf})
    assert other.get('/api/v1/saved').status_code == 200

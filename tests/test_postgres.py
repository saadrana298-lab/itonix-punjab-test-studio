"""Real Postgres regression tests; each test owns an isolated temporary schema."""
import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from flask import g
from flask.testing import FlaskClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from punjab_test_studio.config import TestingConfig
from punjab_test_studio.web import create_app
from punjab_test_studio.web.database import Database, migrate, db
from test_security import register, token

pytestmark = pytest.mark.skipif(not os.environ.get('PTS_TEST_DATABASE_URL'),
                               reason='Requires isolated Postgres test database')


@pytest.fixture
def pg_app():
    url = os.environ['PTS_TEST_DATABASE_URL']
    schema = 'pts_test_' + uuid.uuid4().hex
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
    class Config(TestingConfig):
        DATABASE_URL = make_conninfo(url, options='-c search_path=' + schema)
        SECRET_KEY = 'test-only-signing-key-at-least-32-characters'
        CLOUD_STORAGE = True
        ADMIN_PASSWORD = 'test-admin-password'
    connection = Database({'DATABASE_URL': Config.DATABASE_URL})
    try:
        migrate(connection)
        migrate(connection)  # safe to re-run during maintenance
        yield create_app(Config)
    finally:
        connection.close()
        with psycopg.connect(url, autocommit=True) as cleanup:
            cleanup.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))


def test_accounts_papers_survive_new_app_and_owner_isolation(pg_app):
    client = FlaskClient(pg_app)
    csrf = register(client)
    url = client.post('/generate', data={'csrf_token': csrf, 'level': '10', 'subject': 'Physics'}).location
    assert client.post(url + '/save', data={'csrf_token': csrf}).status_code == 302
    reopened = create_app(type('Config', (), dict(pg_app.config)))
    fresh = FlaskClient(reopened)
    fresh.set_cookie('session', client.get_cookie('session').value)
    assert len(fresh.get('/api/v1/saved').json['saved']) == 1
    saved = fresh.get('/saved/0/open').location
    assert fresh.get(saved + '/paper.pdf').data.startswith(b'%PDF-')
    stranger = FlaskClient(reopened)
    register(stranger, 'stranger@example.test')
    assert stranger.get(saved).status_code == 404


def test_postgres_logout_revokes_copied_cookie(pg_app):
    client = FlaskClient(pg_app)
    csrf = register(client)
    stolen = client.get_cookie('session').value
    client.post('/signout', data={'csrf_token': csrf})
    replay = FlaskClient(pg_app)
    replay.set_cookie('session', stolen)
    assert replay.get('/api/v1/saved').status_code == 401


def test_bound_values_and_transaction_rollback(pg_app):
    with pg_app.app_context():
        with pytest.raises(RuntimeError):
            with db().transaction():
                db().execute('INSERT INTO papers(owner,body) VALUES (?,?)', (42, '{}'))
                raise RuntimeError('Force rollback')
        assert db().execute('SELECT count(*) AS total FROM papers').fetchone()['total'] == 0
        body = json.dumps({'question': "Can ' ? % ; DROP TABLE users; -- remain text?"})
        with db().transaction():
            db().execute('INSERT INTO papers(owner,body) VALUES (?,?)', (42, body))
        assert db().execute('SELECT body FROM papers WHERE owner=?', (42,)).fetchone()['body'] == body


def test_postgres_concurrent_saves(pg_app):
    from punjab_test_studio.web.auth import save_test, read_saved
    def save(i):
        with pg_app.app_context():
            g.user = {'id': 42}
            save_test({'number': i})
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(save, range(40)))
    with pg_app.app_context():
        g.user = {'id': 42}
        assert len(read_saved()) == 40


def test_postgres_concurrent_auth_limit(pg_app):
    def attempt(i):
        client = FlaskClient(pg_app)
        csrf = token(client, '/signup')
        return client.post('/signup', data={'csrf_token': csrf}).status_code
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(30)))
    assert results.count(400) == 20
    assert results.count(429) == 10


def test_cloud_questions_persist_and_feed_generator(pg_app):
    from punjab_test_studio.core.books import add_question, custom_bank_for, delete_question
    with pg_app.app_context():
        add_question('10', 'Physics', 'short', {'question': 'Cloud question?'})
    with pg_app.app_context():
        assert custom_bank_for('10', 'Physics')['short'] == ['Cloud question?']
        assert delete_question('10', 'Physics', 'short', 0) == 'Cloud question?'
        assert custom_bank_for('10', 'Physics')['short'] == []


def test_cloud_book_metadata_survives_new_context(pg_app):
    from punjab_test_studio.core.books import add_book, list_books, delete_book
    with pg_app.app_context():
        book = add_book({'title': 'Cloud reference', 'level': '10'})
    with pg_app.app_context():
        assert any(item['id'] == book['id'] for item in list_books())
        assert delete_book(book['id'])['title'] == 'Cloud reference'


def test_cloud_book_download_rejects_unregistered_paths(pg_app):
    from punjab_test_studio.web.cloud_books import download_book
    with pg_app.app_context(), pytest.raises(KeyError):
        download_book('https://untrusted.invalid/file.pdf')

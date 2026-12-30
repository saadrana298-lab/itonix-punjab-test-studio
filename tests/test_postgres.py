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
        BOOTSTRAP_ADMIN_EMAIL = 'admin@example.test'
    connection = Database({'DATABASE_URL': Config.DATABASE_URL})
    try:
        migrate(connection)
        migrate(connection)  # safe to re-run during maintenance
        yield create_app(Config)
    finally:
        connection.close()
        with psycopg.connect(url, autocommit=True) as cleanup:
            cleanup.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))


def test_postgres_selected_drafts(pg_app):
    from punjab_test_studio.web.questions_bank import create_structured_question

    c = FlaskClient(pg_app)
    csrf = register(c, 'admin@example.test')
    with pg_app.app_context():
        admin = db().execute("SELECT * FROM users WHERE email=?", ('admin@example.test',)).fetchone()
        ids = [create_structured_question(dict(level='9', subject='Mathematics',
            chapter='Real Numbers', kind='short', prompt_text=f'Find the square of {n}'),
            actor=admin)['id'] for n in range(4, 7)]
    response = c.post('/admin/reviewed-questions/approve-selected', data=dict(
        csrf_token=csrf, confirm_review='1', question_id=ids[:2]))
    assert response.status_code == 302 and 'error=' not in response.location
    with pg_app.app_context():
        actual = db().execute("SELECT id FROM questions WHERE review_status='reviewed' ORDER BY id").fetchall()
        assert [row['id'] for row in actual] == ids[:2]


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


def test_postgres_single_use_token_concurrency(pg_app):
    from punjab_test_studio.web.tokens import PURPOSE_PASSWORD_RESET, consume_token, issue_token
    client = FlaskClient(pg_app)
    register(client, 'tok-race@example.test')
    with pg_app.app_context():
        uid = db().execute("SELECT id FROM users WHERE email='tok-race@example.test'").fetchone()['id']
        raw_tok = issue_token(uid, PURPOSE_PASSWORD_RESET)

    def attempt(_i):
        with pg_app.app_context():
            return consume_token(raw_tok, PURPOSE_PASSWORD_RESET) is not None

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(10)))
    assert results.count(True) == 1
    assert results.count(False) == 9


def test_postgres_institute_seat_limit_concurrency(pg_app):
    from punjab_test_studio.web.institutes import create_institute, invite_institute_member
    admin = FlaskClient(pg_app)
    register(admin, 'admin@example.test')
    owner = FlaskClient(pg_app)
    register(owner, 'inst-owner@example.test')
    with pg_app.app_context():
        aid = db().execute("SELECT id FROM users WHERE email='admin@example.test'").fetchone()['id']
        oid = db().execute("SELECT id FROM users WHERE email='inst-owner@example.test'").fetchone()['id']
        inst = create_institute(name='Concurrent School', owner_user_id=oid, seat_limit=3, actor_user_id=aid)

    def invite(i):
        with pg_app.app_context():
            try:
                invite_institute_member(
                    institute_id=inst['id'], email=f'teacher{i}@example.test',
                    name=f'Teacher {i}', role='teacher', actor_user_id=oid,
                )
                return True
            except ValueError:
                return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(invite, range(8)))
    # Seat 1 is the owner, so exactly 2 additional seats may be filled.
    assert results.count(True) == 2
    assert results.count(False) == 6


def test_postgres_concurrent_free_quota_boundary(pg_app):
    from punjab_test_studio.web.billing import QuotaExceededError, commit_generation_credit, reserve_generation_credit
    client = FlaskClient(pg_app)
    register(client, 'pg-quota@example.test')
    with pg_app.app_context():
        u = db().execute("SELECT * FROM users WHERE email='pg-quota@example.test'").fetchone()
        for i in range(13):
            res = reserve_generation_credit(u, idempotency_key=f'pg-pre-{i}')
            commit_generation_credit(res['request_id'])

    def attempt(i):
        with pg_app.app_context():
            u = db().execute("SELECT * FROM users WHERE email='pg-quota@example.test'").fetchone()
            try:
                res = reserve_generation_credit(u, idempotency_key=f'pg-race-{i}')
                commit_generation_credit(res['request_id'])
                return True
            except QuotaExceededError:
                return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(attempt, range(6)))
    assert results.count(True) == 2
    assert results.count(False) == 4


def test_postgres_concurrent_duplicate_payment_approval(pg_app, tmp_path, monkeypatch):
    import io
    from PIL import Image
    from punjab_test_studio.web.billing import (
        DuplicateApprovalError, approve_payment_submission, submit_manual_payment,
        update_billing_settings, update_plan_config,
    )
    monkeypatch.delenv('BLOB_READ_WRITE_TOKEN', raising=False)
    pg_app.config['CLOUD_STORAGE'] = True
    pg_app.config['DATA_DIR'] = str(tmp_path)
    admin = FlaskClient(pg_app)
    register(admin, 'admin@example.test')
    buyer = FlaskClient(pg_app)
    register(buyer, 'pg-buyer@example.test')
    buf = io.BytesIO()
    Image.new('RGB', (40, 40), color=(16, 47, 45)).save(buf, format='PNG')
    png = buf.getvalue()

    with pg_app.app_context():
        a = db().execute("SELECT * FROM users WHERE email='admin@example.test'").fetchone()
        b = db().execute("SELECT * FROM users WHERE email='pg-buyer@example.test'").fetchone()
        update_billing_settings(payment_instructions='IBAN PK00PG', support_contact='help@test', checkout_enabled=True, actor=a)
        update_plan_config(code='premium_teacher', price_major='1500', currency='PKR', billing_enabled=True, default_seat_limit=None, actor=a)
        sub = submit_manual_payment(
            user=b, plan_code='premium_teacher', transaction_reference='PG-REF-1234',
            paid_amount_major='1500', payment_date_str='2026-12-01',
            receipt_bytes=png, receipt_filename='slip.png',
        )
        assert bytes(db().execute('SELECT body FROM private_uploads').fetchone()['body']) == png

    def approve_once(_i):
        with pg_app.app_context():
            a = db().execute("SELECT * FROM users WHERE email='admin@example.test'").fetchone()
            try:
                approve_payment_submission(sub['id'], reviewer=a, reason='Checked bank')
                return True
            except DuplicateApprovalError:
                return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(approve_once, range(6)))
    assert results.count(True) == 1
    assert results.count(False) == 5


def test_postgres_directory_blocks_duplicate_grant(pg_app):
    admin = FlaskClient(pg_app)
    csrf = register(admin, 'admin@example.test')
    teacher = FlaskClient(pg_app)
    register(teacher, 'directory@example.test')
    uid = teacher.get('/api/v1/me').get_json()['user']['id']
    assert 'directory@example.test' in admin.get('/admin/?plan=free').text

    def grant(_):
        with pg_app.app_context():
            from punjab_test_studio.web.billing import grant_complimentary_membership
            actor = db().execute("SELECT * FROM users WHERE email='admin@example.test'").fetchone()
            try:
                grant_complimentary_membership(scope_type='user', target_id=uid, actor=actor,
                    reason='Manual trial', plan_code='premium_teacher', expected_subscription_id=0)
                return True
            except ValueError as exc:
                assert 'Membership changed' in str(exc)
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(grant, range(2))) == [False, True]
    assert 'directory@example.test' in admin.get('/admin/users?plan=premium').text
    ent = teacher.get('/api/v1/me').get_json()['entitlement']
    assert ent['remaining_days'] == 30
    with pg_app.app_context():
        sid = db().execute("SELECT id FROM subscriptions WHERE user_id=? AND status='active'", (uid,)).fetchone()['id']
    assert admin.post(f'/admin/users/{uid}/membership', data=dict(
        action='revoke', subscription_id=sid, reason='Trial over', csrf_token=csrf
    )).status_code == 302
    assert not teacher.get('/api/v1/me').get_json()['entitlement']['unlimited']


def test_postgres_optimistic_concurrency_on_paper_edit(pg_app):
    from punjab_test_studio.core import generate_paper
    from punjab_test_studio.web.papers import RevisionConflictError, create_paper_document, update_draft_document
    client = FlaskClient(pg_app)
    register(client, 'pg-editor@example.test')
    with pg_app.app_context():
        u = db().execute("SELECT * FROM users WHERE email='pg-editor@example.test'").fetchone()
        doc = create_paper_document(generate_paper('9', 'Physics', mcq_count=2, short_count=1, long_count=1),
                                    owner_user_id=u['id'])

    def edit_rev1(i):
        with pg_app.app_context():
            u = db().execute("SELECT * FROM users WHERE email='pg-editor@example.test'").fetchone()
            try:
                update_draft_document(doc['public_id'], user=u, expected_revision=1,
                                      updates={'title': f'Concurrent Edit {i}'})
                return True
            except RevisionConflictError:
                return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(edit_rev1, range(6)))
    assert results.count(True) == 1
    assert results.count(False) == 5


def test_mobile_postgres(pg_app):
    from test_mobile_api import test_mobile_paper_and_quota

    test_mobile_paper_and_quota(pg_app)

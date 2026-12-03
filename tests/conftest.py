"""Shared fixtures: a Flask test client and an isolated saved-tests
library (a temp file, so tests never touch the real one)."""

import pytest

from punjab_test_studio.config import TestingConfig
from punjab_test_studio.web import create_app


@pytest.fixture()
def app(tmp_path):
    class Cfg(TestingConfig):
        SAVED_TESTS_FILE = str(tmp_path / "saved_tests.json")
        DATA_DIR = str(tmp_path)
        ADMIN_PASSWORD = "test-admin-password"
        ALLOW_LOCAL_IMPORT = True

    return create_app(Cfg)


@pytest.fixture()
def client(app):
    from flask.testing import FlaskClient
    class SignedInClient(FlaskClient):
        def open(self, *args, **kwargs):
            method = kwargs.get('method', 'GET').upper()
            if method in {'POST', 'PUT', 'PATCH', 'DELETE'}:
                with self.session_transaction() as session:
                    token = session.get('csrf', '')
                headers = dict(kwargs.get('headers') or {})
                headers.setdefault('X-CSRF-Token', token)
                kwargs['headers'] = headers
            return super().open(*args, **kwargs)
    app.test_client_class = SignedInClient
    client = app.test_client()
    client.get('/signup')
    client.post('/signup', data={'name':'Test Teacher','email':'teacher@example.test',
        'password':'Testing-passphrase-123','confirm_password':'Testing-passphrase-123'})
    client.get('/')
    client.post('/admin/login', data={'password':'test-admin-password'})
    return client

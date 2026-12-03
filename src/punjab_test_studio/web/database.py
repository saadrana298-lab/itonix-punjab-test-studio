"""Request-scoped SQLite/Postgres connections and explicit schema migration."""
import hashlib
import sqlite3
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from flask import current_app, g

INTEGRITY_ERRORS = (sqlite3.IntegrityError, psycopg.IntegrityError)


class Database:
    def __init__(self, config):
        self.postgres = bool(config.get('DATABASE_URL'))
        if self.postgres:
            self.connection = psycopg.connect(
                config['DATABASE_URL'], autocommit=True, row_factory=dict_row,
                connect_timeout=15, prepare_threshold=None)
        else:
            self.connection = sqlite3.connect(config['DATABASE'], timeout=20,
                                              isolation_level=None)
            self.connection.row_factory = sqlite3.Row

    def execute(self, sql, parameters=()):
        # Only application-owned SQL constants use this qmark interface.
        # Parameter VALUES are always passed separately to the driver.
        if self.postgres:
            sql = sql.replace('?', '%s')
        return self.connection.execute(sql, parameters)

    @contextmanager
    def transaction(self):
        if self.postgres:
            with self.connection.transaction():
                yield self
        else:
            self.connection.execute('BEGIN IMMEDIATE')
            try:
                yield self
            except BaseException:
                self.connection.rollback()
                raise
            else:
                self.connection.commit()

    def lock(self, name):
        if self.postgres:
            key = int.from_bytes(hashlib.sha256(name.encode()).digest()[:8],
                                 'big', signed=True)
            self.execute('SELECT pg_advisory_xact_lock(?)', (key,))

    def close(self):
        self.connection.close()


def db():
    if 'db' not in g:
        g.db = Database(current_app.config)
    return g.db


def migrate(connection):
    """Idempotent initial schema; serialize concurrent migration runners."""
    identity = 'BIGSERIAL PRIMARY KEY' if connection.postgres else 'INTEGER PRIMARY KEY'
    with connection.transaction():
        connection.lock('itonix-schema-v1')
        statements = [
            f'CREATE TABLE IF NOT EXISTS users (id {identity}, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, password TEXT NOT NULL)',
            f'CREATE TABLE IF NOT EXISTS papers (id {identity}, owner BIGINT NOT NULL, body TEXT NOT NULL)',
            'CREATE INDEX IF NOT EXISTS papers_owner ON papers(owner, id)',
            'CREATE TABLE IF NOT EXISTS attempts (identity TEXT NOT NULL, at DOUBLE PRECISION NOT NULL)',
            'CREATE INDEX IF NOT EXISTS attempts_lookup ON attempts(identity, at)',
            'CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, user_id BIGINT NOT NULL, expires DOUBLE PRECISION NOT NULL)',
            'CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires)',
            'CREATE TABLE IF NOT EXISTS custom_books (id TEXT PRIMARY KEY, body TEXT NOT NULL)',
            f'CREATE TABLE IF NOT EXISTS custom_questions (id {identity}, bank_key TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL)',
            'CREATE INDEX IF NOT EXISTS questions_bank ON custom_questions(bank_key, kind, id)',
            'CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY)',
            'INSERT INTO schema_version(version) VALUES (1) ON CONFLICT (version) DO NOTHING',
        ]
        for statement in statements:
            connection.execute(statement)

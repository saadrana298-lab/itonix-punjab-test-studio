"""Request-scoped SQLite/Postgres connections and explicit schema migrations."""
import hashlib
import sqlite3
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from flask import current_app, g

from .time_utils import db_timestamp, utc_now

INTEGRITY_ERRORS = (sqlite3.IntegrityError, psycopg.IntegrityError)
CURRENT_SCHEMA_VERSION = 9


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
            self.connection.execute('PRAGMA foreign_keys = ON')

    def ts(self, dt=None):
        """Convert a UTC datetime (default now) to driver parameter form."""
        return db_timestamp(utc_now() if dt is None else dt, self.postgres)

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


def _sqlite_columns(connection, table_name):
    rows = connection.execute(f'PRAGMA table_info({table_name})').fetchall()
    return {row['name'] for row in rows}


def _add_column_if_missing(connection, table_name, column_name, pg_type, sqlite_type):
    if connection.postgres:
        connection.execute(
            f'ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {column_name} {pg_type}')
    else:
        if column_name not in _sqlite_columns(connection, table_name):
            connection.execute(
                f'ALTER TABLE {table_name} ADD COLUMN {column_name} {sqlite_type}')


def _migrate_v1(connection):
    identity = 'BIGSERIAL PRIMARY KEY' if connection.postgres else 'INTEGER PRIMARY KEY'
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


def _migrate_v2(connection):
    """Phase 2 additive schema: named roles, recovery/invite tokens, institutes, audit."""
    identity = 'BIGSERIAL PRIMARY KEY' if connection.postgres else 'INTEGER PRIMARY KEY'
    ts_type = 'TIMESTAMPTZ' if connection.postgres else 'TEXT'
    id_ref = 'BIGINT' if connection.postgres else 'INTEGER'

    _add_column_if_missing(connection, 'users', 'created_at', 'TIMESTAMPTZ', 'TEXT')
    _add_column_if_missing(connection, 'users', 'free_cycle_anchor_at', 'TIMESTAMPTZ', 'TEXT')
    _add_column_if_missing(connection, 'users', 'email_verified_at', 'TIMESTAMPTZ', 'TEXT')
    _add_column_if_missing(connection, 'users', 'status', "TEXT NOT NULL DEFAULT 'active'", "TEXT NOT NULL DEFAULT 'active'")
    _add_column_if_missing(connection, 'users', 'platform_role', "TEXT NOT NULL DEFAULT 'user'", "TEXT NOT NULL DEFAULT 'user'")
    _add_column_if_missing(connection, 'users', 'password_changed_at', 'TIMESTAMPTZ', 'TEXT')
    _add_column_if_missing(connection, 'users', 'timezone', "TEXT NOT NULL DEFAULT 'Asia/Karachi'", "TEXT NOT NULL DEFAULT 'Asia/Karachi'")

    now_param = connection.ts()
    connection.execute('UPDATE users SET created_at = ? WHERE created_at IS NULL', (now_param,))
    connection.execute(
        'UPDATE users SET free_cycle_anchor_at = COALESCE(created_at, ?) WHERE free_cycle_anchor_at IS NULL',
        (now_param,))
    connection.execute('CREATE INDEX IF NOT EXISTS users_role_status ON users(platform_role, status)')

    statements = [
        f'''CREATE TABLE IF NOT EXISTS institutes (
            id {identity},
            name TEXT NOT NULL,
            slug TEXT NOT NULL UNIQUE,
            owner_user_id {id_ref} NOT NULL REFERENCES users(id),
            status TEXT NOT NULL DEFAULT 'active',
            seat_limit INTEGER NOT NULL DEFAULT 5,
            created_at {ts_type} NOT NULL,
            updated_at {ts_type} NOT NULL
        )''',
        'CREATE INDEX IF NOT EXISTS institutes_owner ON institutes(owner_user_id)',
        f'''CREATE TABLE IF NOT EXISTS institute_members (
            id {identity},
            institute_id {id_ref} NOT NULL REFERENCES institutes(id) ON DELETE CASCADE,
            user_id {id_ref} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            invited_by_user_id {id_ref} REFERENCES users(id),
            joined_at {ts_type},
            updated_at {ts_type} NOT NULL,
            UNIQUE(institute_id, user_id)
        )''',
        'CREATE INDEX IF NOT EXISTS institute_members_user ON institute_members(user_id, status)',
        'CREATE INDEX IF NOT EXISTS institute_members_inst ON institute_members(institute_id, status)',
        f'''CREATE TABLE IF NOT EXISTS auth_tokens (
            id {identity},
            token_hash TEXT NOT NULL UNIQUE,
            user_id {id_ref} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            purpose TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{{}}',
            expires_at {ts_type} NOT NULL,
            used_at {ts_type},
            created_at {ts_type} NOT NULL,
            created_by_user_id {id_ref} REFERENCES users(id)
        )''',
        'CREATE INDEX IF NOT EXISTS auth_tokens_user_purpose ON auth_tokens(user_id, purpose)',
        'CREATE INDEX IF NOT EXISTS auth_tokens_expires ON auth_tokens(expires_at)',
        f'''CREATE TABLE IF NOT EXISTS audit_events (
            id {identity},
            created_at {ts_type} NOT NULL,
            actor_user_id {id_ref} REFERENCES users(id),
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            institute_id {id_ref} REFERENCES institutes(id),
            action TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            metadata_json TEXT NOT NULL DEFAULT '{{}}',
            ip_address TEXT NOT NULL DEFAULT ''
        )''',
        'CREATE INDEX IF NOT EXISTS audit_events_created ON audit_events(created_at)',
        'CREATE INDEX IF NOT EXISTS audit_events_target ON audit_events(target_type, target_id)',
        'CREATE INDEX IF NOT EXISTS audit_events_inst ON audit_events(institute_id, created_at)',
    ]
    for statement in statements:
        connection.execute(statement)

    _add_column_if_missing(connection, 'sessions', 'created_at', 'TIMESTAMPTZ', 'TEXT')
    _add_column_if_missing(connection, 'sessions', 'revoked_at', 'TIMESTAMPTZ', 'TEXT')
    _add_column_if_missing(connection, 'sessions', 'active_institute_id', 'BIGINT', 'INTEGER')
    _add_column_if_missing(connection, 'papers', 'institute_id', 'BIGINT', 'INTEGER')
    connection.execute('CREATE INDEX IF NOT EXISTS papers_institute ON papers(institute_id, id)')
    connection.execute('INSERT INTO schema_version(version) VALUES (2) ON CONFLICT (version) DO NOTHING')


def _migrate_v3(connection):
    """Phase 3 additive schema: plans, subscriptions, manual billing, atomic quotas."""
    identity = 'BIGSERIAL PRIMARY KEY' if connection.postgres else 'INTEGER PRIMARY KEY'
    ts_type = 'TIMESTAMPTZ' if connection.postgres else 'TEXT'
    id_ref = 'BIGINT' if connection.postgres else 'INTEGER'
    now_param = connection.ts()

    statements = [
        f'''CREATE TABLE IF NOT EXISTS plans (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            billing_enabled INTEGER NOT NULL DEFAULT 0,
            price_minor INTEGER,
            currency TEXT NOT NULL DEFAULT 'PKR',
            duration_days INTEGER NOT NULL DEFAULT 30,
            default_seat_limit INTEGER,
            features_json TEXT NOT NULL DEFAULT '{{}}',
            updated_at {ts_type} NOT NULL,
            updated_by_user_id {id_ref} REFERENCES users(id)
        )''',
        f'''CREATE TABLE IF NOT EXISTS billing_settings (
            id INTEGER PRIMARY KEY,
            payment_instructions TEXT NOT NULL DEFAULT '',
            support_contact TEXT NOT NULL DEFAULT '',
            checkout_enabled INTEGER NOT NULL DEFAULT 0,
            updated_at {ts_type} NOT NULL,
            updated_by_user_id {id_ref} REFERENCES users(id)
        )''',
        f'''CREATE TABLE IF NOT EXISTS subscriptions (
            id {identity},
            scope_type TEXT NOT NULL,
            user_id {id_ref} REFERENCES users(id) ON DELETE CASCADE,
            institute_id {id_ref} REFERENCES institutes(id) ON DELETE CASCADE,
            plan_code TEXT NOT NULL REFERENCES plans(code),
            status TEXT NOT NULL DEFAULT 'active',
            starts_at {ts_type} NOT NULL,
            expires_at {ts_type} NOT NULL,
            seat_limit INTEGER,
            source TEXT NOT NULL,
            payment_submission_id {id_ref},
            granted_by_user_id {id_ref} REFERENCES users(id),
            grant_reason TEXT NOT NULL DEFAULT '',
            revoked_at {ts_type},
            revoked_by_user_id {id_ref} REFERENCES users(id),
            revoke_reason TEXT NOT NULL DEFAULT '',
            created_at {ts_type} NOT NULL,
            updated_at {ts_type} NOT NULL
        )''',
        'CREATE INDEX IF NOT EXISTS subscriptions_user_lookup ON subscriptions(user_id, status, expires_at)',
        'CREATE INDEX IF NOT EXISTS subscriptions_inst_lookup ON subscriptions(institute_id, status, expires_at)',
        f'''CREATE TABLE IF NOT EXISTS payment_submissions (
            id {identity},
            user_id {id_ref} NOT NULL REFERENCES users(id),
            institute_id {id_ref} REFERENCES institutes(id),
            plan_code TEXT NOT NULL REFERENCES plans(code),
            requested_seat_limit INTEGER,
            snapshot_plan_name TEXT NOT NULL,
            snapshot_price_minor INTEGER NOT NULL,
            snapshot_currency TEXT NOT NULL,
            transaction_reference TEXT NOT NULL,
            normalized_reference TEXT NOT NULL,
            paid_amount_minor INTEGER NOT NULL,
            payment_date TEXT NOT NULL,
            payer_note TEXT NOT NULL DEFAULT '',
            receipt_storage_key TEXT NOT NULL,
            receipt_filename TEXT NOT NULL,
            receipt_mime TEXT NOT NULL,
            receipt_size_bytes INTEGER NOT NULL,
            receipt_sha256 TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending_review',
            reviewer_user_id {id_ref} REFERENCES users(id),
            reviewed_at {ts_type},
            decision_reason TEXT NOT NULL DEFAULT '',
            approved_subscription_id {id_ref} UNIQUE REFERENCES subscriptions(id),
            acknowledgement_no TEXT UNIQUE,
            created_at {ts_type} NOT NULL,
            updated_at {ts_type} NOT NULL
        )''',
        'CREATE INDEX IF NOT EXISTS payment_submissions_user ON payment_submissions(user_id, created_at)',
        'CREATE INDEX IF NOT EXISTS payment_submissions_status ON payment_submissions(status, created_at)',
        'CREATE INDEX IF NOT EXISTS payment_submissions_ref ON payment_submissions(normalized_reference)',
        f'''CREATE TABLE IF NOT EXISTS payment_events (
            id {identity},
            payment_submission_id {id_ref} NOT NULL REFERENCES payment_submissions(id) ON DELETE CASCADE,
            actor_user_id {id_ref} REFERENCES users(id),
            event_type TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at {ts_type} NOT NULL
        )''',
        'CREATE INDEX IF NOT EXISTS payment_events_sub ON payment_events(payment_submission_id, id)',
        f'''CREATE TABLE IF NOT EXISTS generation_requests (
            id {identity},
            user_id {id_ref} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            institute_id {id_ref} REFERENCES institutes(id),
            idempotency_key TEXT NOT NULL,
            cycle_start_at {ts_type},
            cycle_end_at {ts_type},
            requested_credits INTEGER NOT NULL DEFAULT 1,
            consumed_credits INTEGER NOT NULL DEFAULT 0,
            billing_mode TEXT NOT NULL,
            status TEXT NOT NULL,
            result_token TEXT NOT NULL DEFAULT '',
            result_json TEXT NOT NULL DEFAULT '',
            error_message TEXT NOT NULL DEFAULT '',
            created_at {ts_type} NOT NULL,
            finalized_at {ts_type},
            UNIQUE(user_id, idempotency_key)
        )''',
        'CREATE INDEX IF NOT EXISTS gen_req_quota ON generation_requests(user_id, billing_mode, cycle_start_at, status)',
    ]
    for statement in statements:
        connection.execute(statement)

    # Seed plan definitions with paid checkout DISABLED and NULL prices until
    # an administrator configures real prices and payment instructions.
    plan_seeds = [
        ('free', 'Free', 1, 0, 0, 'PKR', 30, None,
         '{"monthly_paper_limit": 15, "custom_branding": false, "shared_workspace": false}', now_param),
        ('premium_teacher', 'Premium Teacher', 1, 0, None, 'PKR', 30, None,
         '{"monthly_paper_limit": null, "custom_branding": true, "shared_workspace": false}', now_param),
        ('institute', 'Institute Plan', 1, 0, None, 'PKR', 30, 10,
         '{"monthly_paper_limit": null, "custom_branding": true, "shared_workspace": true}', now_param),
    ]
    for seed in plan_seeds:
        connection.execute(
            'INSERT INTO plans(code, name, is_active, billing_enabled, price_minor, currency, '
            'duration_days, default_seat_limit, features_json, updated_at) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (code) DO NOTHING',
            seed,
        )
    connection.execute(
        "INSERT INTO billing_settings(id, payment_instructions, support_contact, checkout_enabled, updated_at) "
        "VALUES (1, '', '', 0, ?) ON CONFLICT (id) DO NOTHING",
        (now_param,),
    )
    connection.execute('INSERT INTO schema_version(version) VALUES (3) ON CONFLICT (version) DO NOTHING')


def _migrate_v4(connection):
    """Phase 4 additive schema: persistent paper snapshots, drafts, finalized versions, revisions."""
    identity = 'BIGSERIAL PRIMARY KEY' if connection.postgres else 'INTEGER PRIMARY KEY'
    ts_type = 'TIMESTAMPTZ' if connection.postgres else 'TEXT'
    id_ref = 'BIGINT' if connection.postgres else 'INTEGER'

    statements = [
        f'''CREATE TABLE IF NOT EXISTS paper_documents (
            id {identity},
            public_id TEXT NOT NULL UNIQUE,
            owner_user_id {id_ref} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            institute_id {id_ref} REFERENCES institutes(id) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'draft',
            current_revision INTEGER NOT NULL DEFAULT 1,
            replace_count INTEGER NOT NULL DEFAULT 0,
            title TEXT NOT NULL,
            level TEXT NOT NULL,
            subject TEXT NOT NULL,
            board TEXT NOT NULL,
            medium TEXT NOT NULL,
            total_marks INTEGER NOT NULL,
            legacy_paper_id {id_ref} UNIQUE,
            created_at {ts_type} NOT NULL,
            updated_at {ts_type} NOT NULL,
            finalized_at {ts_type}
        )''',
        'CREATE INDEX IF NOT EXISTS paper_docs_owner ON paper_documents(owner_user_id, institute_id, updated_at)',
        'CREATE INDEX IF NOT EXISTS paper_docs_inst ON paper_documents(institute_id, updated_at)',
        f'''CREATE TABLE IF NOT EXISTS paper_revisions (
            id {identity},
            paper_document_id {id_ref} NOT NULL REFERENCES paper_documents(id) ON DELETE CASCADE,
            revision_no INTEGER NOT NULL,
            snapshot_json TEXT NOT NULL,
            edited_by_user_id {id_ref} REFERENCES users(id),
            change_summary TEXT NOT NULL DEFAULT '',
            created_at {ts_type} NOT NULL,
            UNIQUE(paper_document_id, revision_no)
        )''',
        'CREATE INDEX IF NOT EXISTS paper_rev_doc ON paper_revisions(paper_document_id, revision_no)',
        'INSERT INTO schema_version(version) VALUES (4) ON CONFLICT (version) DO NOTHING',
    ]
    for statement in statements:
        connection.execute(statement)


def _migrate_v5(connection):
    """Phase 5 additive schema: structured reviewed question bank and Google Drive library sync."""
    identity = 'BIGSERIAL PRIMARY KEY' if connection.postgres else 'INTEGER PRIMARY KEY'
    ts_type = 'TIMESTAMPTZ' if connection.postgres else 'TEXT'
    id_ref = 'BIGINT' if connection.postgres else 'INTEGER'

    statements = [
        f'''CREATE TABLE IF NOT EXISTS library_books (
            id {identity},
            source_type TEXT NOT NULL DEFAULT 'google_drive',
            drive_file_id TEXT UNIQUE,
            drive_folder_id TEXT NOT NULL DEFAULT '',
            drive_path TEXT NOT NULL DEFAULT '',
            drive_md5 TEXT NOT NULL DEFAULT '',
            drive_modified_at {ts_type},
            storage_key TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            level TEXT NOT NULL DEFAULT '',
            subject TEXT NOT NULL DEFAULT '',
            medium TEXT NOT NULL DEFAULT 'English Medium',
            board TEXT NOT NULL DEFAULT '',
            edition TEXT NOT NULL DEFAULT '',
            year TEXT NOT NULL DEFAULT '',
            author TEXT NOT NULL DEFAULT '',
            publisher TEXT NOT NULL DEFAULT '',
            chapters_json TEXT NOT NULL DEFAULT '[]',
            catalogue_meta_json TEXT NOT NULL DEFAULT '{{}}',
            size_bytes BIGINT NOT NULL DEFAULT 0,
            mime_type TEXT NOT NULL DEFAULT 'application/pdf',
            sync_status TEXT NOT NULL DEFAULT 'active',
            publication_status TEXT NOT NULL DEFAULT 'draft',
            last_seen_at {ts_type},
            reviewed_by_user_id {id_ref} REFERENCES users(id),
            reviewed_at {ts_type},
            created_at {ts_type} NOT NULL,
            updated_at {ts_type} NOT NULL
        )''',
        'CREATE INDEX IF NOT EXISTS lib_books_status ON library_books(source_type, sync_status, publication_status)',
        'CREATE INDEX IF NOT EXISTS lib_books_level_sub ON library_books(level, subject)',
        f'''CREATE TABLE IF NOT EXISTS drive_sync_runs (
            id {identity},
            started_by_user_id {id_ref} REFERENCES users(id),
            root_folder_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'running',
            cursor_json TEXT NOT NULL DEFAULT '{{}}',
            files_discovered INTEGER NOT NULL DEFAULT 0,
            files_added INTEGER NOT NULL DEFAULT 0,
            files_updated INTEGER NOT NULL DEFAULT 0,
            files_marked_missing INTEGER NOT NULL DEFAULT 0,
            error_summary TEXT NOT NULL DEFAULT '',
            started_at {ts_type} NOT NULL,
            updated_at {ts_type} NOT NULL,
            completed_at {ts_type}
        )''',
        'CREATE INDEX IF NOT EXISTS drive_sync_status ON drive_sync_runs(root_folder_id, id)',
        f'''CREATE TABLE IF NOT EXISTS questions (
            id {identity},
            scope TEXT NOT NULL DEFAULT 'platform',
            institute_id {id_ref} REFERENCES institutes(id) ON DELETE CASCADE,
            level TEXT NOT NULL,
            subject TEXT NOT NULL,
            chapter TEXT NOT NULL DEFAULT '',
            medium TEXT NOT NULL DEFAULT 'English Medium',
            board TEXT NOT NULL DEFAULT '',
            textbook_edition TEXT NOT NULL DEFAULT '',
            source_book_id {id_ref} REFERENCES library_books(id) ON DELETE SET NULL,
            source_page_ref TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL,
            prompt_text TEXT NOT NULL,
            options_json TEXT NOT NULL DEFAULT '[]',
            correct_answer TEXT NOT NULL DEFAULT '',
            default_marks INTEGER NOT NULL DEFAULT 1,
            difficulty TEXT NOT NULL DEFAULT '',
            review_status TEXT NOT NULL DEFAULT 'draft',
            is_legacy_import INTEGER NOT NULL DEFAULT 0,
            created_by_user_id {id_ref} REFERENCES users(id),
            reviewed_by_user_id {id_ref} REFERENCES users(id),
            reviewed_at {ts_type},
            review_note TEXT NOT NULL DEFAULT '',
            created_at {ts_type} NOT NULL,
            updated_at {ts_type} NOT NULL
        )''',
        'CREATE INDEX IF NOT EXISTS questions_filter ON questions(scope, institute_id, level, subject, chapter, medium, kind, review_status)',
        'CREATE INDEX IF NOT EXISTS questions_review ON questions(review_status, level, subject)',
        'INSERT INTO schema_version(version) VALUES (5) ON CONFLICT (version) DO NOTHING',
    ]
    for statement in statements:
        connection.execute(statement)


def _migrate_v6(connection):
    """Phase 6 additive schema: saved paper patterns and multi-version A/B/C paper sets."""
    identity = 'BIGSERIAL PRIMARY KEY' if connection.postgres else 'INTEGER PRIMARY KEY'
    ts_type = 'TIMESTAMPTZ' if connection.postgres else 'TEXT'
    id_ref = 'BIGINT' if connection.postgres else 'INTEGER'

    statements = [
        f'''CREATE TABLE IF NOT EXISTS paper_patterns (
            id {identity},
            scope TEXT NOT NULL DEFAULT 'personal',
            owner_user_id {id_ref} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            institute_id {id_ref} REFERENCES institutes(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            level TEXT NOT NULL,
            subject TEXT NOT NULL,
            medium TEXT NOT NULL DEFAULT 'English Medium',
            board TEXT NOT NULL DEFAULT '',
            exam_year TEXT NOT NULL DEFAULT '',
            time_allowed INTEGER NOT NULL DEFAULT 90,
            passing_percent INTEGER NOT NULL DEFAULT 40,
            definition_json TEXT NOT NULL,
            is_verified_board_pattern INTEGER NOT NULL DEFAULT 0,
            created_at {ts_type} NOT NULL,
            updated_at {ts_type} NOT NULL
        )''',
        'CREATE INDEX IF NOT EXISTS paper_patterns_owner ON paper_patterns(owner_user_id, institute_id)',
        f'''CREATE TABLE IF NOT EXISTS paper_sets (
            id {identity},
            public_id TEXT NOT NULL UNIQUE,
            owner_user_id {id_ref} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            institute_id {id_ref} REFERENCES institutes(id) ON DELETE CASCADE,
            pattern_id {id_ref} REFERENCES paper_patterns(id) ON DELETE SET NULL,
            version_count INTEGER NOT NULL DEFAULT 1,
            generation_mode TEXT NOT NULL DEFAULT 'legacy_practice',
            created_at {ts_type} NOT NULL
        )''',
        'CREATE INDEX IF NOT EXISTS paper_sets_owner ON paper_sets(owner_user_id, institute_id)',
    ]
    for statement in statements:
        connection.execute(statement)

    _add_column_if_missing(connection, 'paper_documents', 'paper_set_id', 'BIGINT', 'INTEGER')
    _add_column_if_missing(connection, 'paper_documents', 'version_label', "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''")
    connection.execute('CREATE INDEX IF NOT EXISTS paper_docs_set ON paper_documents(paper_set_id, version_label)')
    connection.execute('INSERT INTO schema_version(version) VALUES (6) ON CONFLICT (version) DO NOTHING')


def _migrate_v7(connection):
    """Phase 7 additive schema: custom branding profiles and paper branding/marking-table snapshots."""
    identity = 'BIGSERIAL PRIMARY KEY' if connection.postgres else 'INTEGER PRIMARY KEY'
    ts_type = 'TIMESTAMPTZ' if connection.postgres else 'TEXT'
    id_ref = 'BIGINT' if connection.postgres else 'INTEGER'

    connection.execute(
        f'''CREATE TABLE IF NOT EXISTS branding_profiles (
            id {identity},
            scope_type TEXT NOT NULL,
            user_id {id_ref} UNIQUE REFERENCES users(id) ON DELETE CASCADE,
            institute_id {id_ref} UNIQUE REFERENCES institutes(id) ON DELETE CASCADE,
            display_name TEXT NOT NULL DEFAULT '',
            address TEXT NOT NULL DEFAULT '',
            contact_details TEXT NOT NULL DEFAULT '',
            header_note TEXT NOT NULL DEFAULT '',
            footer_text TEXT NOT NULL DEFAULT '',
            logo_storage_key TEXT NOT NULL DEFAULT '',
            logo_width INTEGER NOT NULL DEFAULT 0,
            logo_height INTEGER NOT NULL DEFAULT 0,
            watermark_enabled INTEGER NOT NULL DEFAULT 1,
            watermark_mode TEXT NOT NULL DEFAULT 'logo',
            watermark_text TEXT NOT NULL DEFAULT '',
            watermark_opacity REAL NOT NULL DEFAULT 0.06,
            updated_at {ts_type} NOT NULL,
            updated_by_user_id {id_ref} REFERENCES users(id)
        )'''
    )
    _add_column_if_missing(connection, 'paper_documents', 'show_marking_table', 'INTEGER NOT NULL DEFAULT 0', 'INTEGER NOT NULL DEFAULT 0')
    _add_column_if_missing(connection, 'paper_documents', 'branding_snapshot_json', "TEXT NOT NULL DEFAULT '{}'", "TEXT NOT NULL DEFAULT '{}'")
    connection.execute('INSERT INTO schema_version(version) VALUES (7) ON CONFLICT (version) DO NOTHING')


def _migrate_v8(connection):
    """Retire new institute sales without dropping historical subscriptions or payments."""
    if connection.execute("SELECT 1 FROM schema_version WHERE version=8").fetchone():
        return
    binary = "BYTEA" if connection.postgres else "BLOB"
    timestamp = "TIMESTAMPTZ" if connection.postgres else "TEXT"
    connection.execute(f"""CREATE TABLE IF NOT EXISTS private_uploads (
        storage_key TEXT PRIMARY KEY, body {binary} NOT NULL, created_at {timestamp} NOT NULL
    )""")
    now = connection.ts()
    connection.execute(
        "UPDATE plans SET name='Premium', price_minor=59900, currency='PKR', duration_days=30, "
        "is_active=1, updated_at=? WHERE code='premium_teacher'", (now,))
    connection.execute(
        "UPDATE plans SET is_active=0, billing_enabled=0, updated_at=? WHERE code='institute'", (now,))
    connection.execute("INSERT INTO schema_version(version) VALUES (8)")


def _migrate_v9(connection):
    if connection.execute("SELECT 1 FROM schema_version WHERE version=9").fetchone():
        return
    ts = "TIMESTAMPTZ" if connection.postgres else "TEXT"
    connection.execute(f"""CREATE TABLE IF NOT EXISTS board_drafts (
        id TEXT PRIMARY KEY, owner_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title TEXT NOT NULL, subject TEXT NOT NULL, lang TEXT NOT NULL,
        snapshot TEXT NOT NULL, revision INTEGER NOT NULL, updated_at {ts} NOT NULL
    )""")
    connection.execute("CREATE INDEX IF NOT EXISTS board_drafts_owner ON board_drafts(owner_id,updated_at)")
    connection.execute("INSERT INTO schema_version(version) VALUES (9)")


def migrate(connection):
    """Apply all additive schema migrations safely and idempotently."""
    with connection.transaction():
        connection.lock('itonix-schema-v1')
        _migrate_v1(connection)
        connection.lock('itonix-schema-v2')
        _migrate_v2(connection)
        connection.lock('itonix-schema-v3')
        _migrate_v3(connection)
        connection.lock('itonix-schema-v4')
        _migrate_v4(connection)
        connection.lock('itonix-schema-v5')
        _migrate_v5(connection)
        connection.lock('itonix-schema-v6')
        _migrate_v6(connection)
        connection.lock('itonix-schema-v7')
        _migrate_v7(connection)
        connection.lock('itonix-schema-v8')
        _migrate_v8(connection)
        connection.lock('itonix-schema-v9')
        _migrate_v9(connection)

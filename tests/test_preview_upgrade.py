"""Regression test for upgrading a v1 SQLite database through schema v8."""

from punjab_test_studio.web.database import (
    CURRENT_SCHEMA_VERSION,
    Database,
    _migrate_v1,
    migrate,
)


def test_sqlite_upgrade_from_v1_is_idempotent_and_preserves_data(tmp_path):
    db_path = tmp_path / "upgrade.sqlite3"
    conn = Database({"DATABASE": str(db_path)})
    try:
        with conn.transaction():
            _migrate_v1(conn)
            conn.execute(
                "INSERT INTO users (id, name, email, password) VALUES (?, ?, ?, ?)",
                (1, "Old Teacher", "old@example.test", "hash"),
            )
            conn.execute(
                "INSERT INTO papers (id, owner, body) VALUES (?, ?, ?)",
                (1, 1, '{"title":"Old Paper"}'),
            )

        migrate(conn)
        migrate(conn)

        user = conn.execute(
            "SELECT name, email FROM users WHERE id = ?", (1,)
        ).fetchone()
        assert user is not None
        assert user["name"] == "Old Teacher"
        assert user["email"] == "old@example.test"

        paper = conn.execute(
            "SELECT owner, body FROM papers WHERE id = ?", (1,)
        ).fetchone()
        assert paper is not None
        assert paper["owner"] == 1
        assert paper["body"] == '{"title":"Old Paper"}'

        version_row = conn.execute(
            "SELECT version FROM schema_version WHERE version = ?",
            (CURRENT_SCHEMA_VERSION,),
        ).fetchone()
        assert version_row is not None
        assert version_row["version"] == 8

        plans = {
            row["code"]: row["is_active"]
            for row in conn.execute("SELECT code, is_active FROM plans").fetchall()
        }
        assert plans["premium_teacher"] == 1
        assert plans["institute"] == 0
    finally:
        conn.close()

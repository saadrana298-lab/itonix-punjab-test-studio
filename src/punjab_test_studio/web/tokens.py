"""Cryptographically random, short-lived, single-use authentication tokens."""

from datetime import timedelta
import hashlib
import json
import secrets

from .database import db
from .time_utils import parse_utc, utc_now

PURPOSE_EMAIL_VERIFY = "email_verify"
PURPOSE_PASSWORD_RESET = "password_reset"
PURPOSE_ADMIN_INVITE = "admin_invite"
PURPOSE_INSTITUTE_INVITE = "institute_invite"

DEFAULT_TTLS = {
    PURPOSE_EMAIL_VERIFY: 24 * 3600,
    PURPOSE_PASSWORD_RESET: 30 * 60,
    PURPOSE_ADMIN_INVITE: 72 * 3600,
    PURPOSE_INSTITUTE_INVITE: 72 * 3600,
}


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(str(raw_token).encode("utf-8")).hexdigest()


def issue_token(
    user_id: int,
    purpose: str,
    *,
    payload: dict | None = None,
    ttl_seconds: int | None = None,
    created_by_user_id: int | None = None,
    invalidate_previous: bool = True,
    connection=None,
) -> str:
    """Create a single-use token, storing only its SHA-256 hash in the database."""
    if purpose not in DEFAULT_TTLS:
        raise ValueError(f"Unknown token purpose: {purpose!r}")
    ttl = int(ttl_seconds if ttl_seconds is not None else DEFAULT_TTLS[purpose])
    raw = secrets.token_urlsafe(32)
    digest = hash_token(raw)
    now = utc_now()
    expires = now + timedelta(seconds=ttl)
    body = json.dumps(payload or {}, ensure_ascii=False, sort_keys=True)
    conn = connection or db()

    def _write(c):
        if invalidate_previous:
            c.execute(
                "UPDATE auth_tokens SET used_at=? WHERE user_id=? AND purpose=? AND used_at IS NULL",
                (c.ts(now), user_id, purpose),
            )
        c.execute(
            "INSERT INTO auth_tokens("
            "token_hash, user_id, purpose, payload_json, expires_at, created_at, created_by_user_id"
            ") VALUES (?, ?, ?, ?, ?, ?, ?)",
            (digest, user_id, purpose, body, c.ts(expires), c.ts(now), created_by_user_id),
        )

    if connection is not None:
        _write(conn)
    else:
        with conn.transaction():
            _write(conn)
    return raw


def _hydrate_row(row):
    item = dict(row)
    try:
        item["payload"] = json.loads(item.get("payload_json") or "{}")
    except ValueError:
        item["payload"] = {}
    return item


def inspect_token(raw_token: str, purposes) -> dict | None:
    """Validate a token without consuming it (safe for GET confirmation pages)."""
    if not raw_token or len(raw_token) > 256:
        return None
    allowed = (purposes,) if isinstance(purposes, str) else tuple(purposes)
    digest = hash_token(raw_token)
    row = db().execute(
        "SELECT id, token_hash, user_id, purpose, payload_json, expires_at, used_at, created_at, created_by_user_id "
        "FROM auth_tokens WHERE token_hash=?",
        (digest,),
    ).fetchone()
    if row is None:
        return None
    if row["purpose"] not in allowed or row["used_at"] is not None:
        return None
    expires_at = parse_utc(row["expires_at"])
    if expires_at is None or expires_at <= utc_now():
        return None
    return _hydrate_row(row)


def revoke_institute_invite_tokens(user_id: int, institute_id: int, *, connection=None) -> int:
    """Revoke unused institute_invite tokens belonging only to the specified institute."""
    conn = connection or db()
    now = utc_now()
    rows = conn.execute(
        "SELECT id, payload_json FROM auth_tokens "
        "WHERE user_id=? AND purpose=? AND used_at IS NULL",
        (int(user_id), PURPOSE_INSTITUTE_INVITE),
    ).fetchall()
    revoked = 0
    for r in rows:
        try:
            payload = json.loads(r["payload_json"] or "{}")
        except ValueError:
            payload = {}
        if payload.get("institute_id") == int(institute_id):
            conn.execute(
                "UPDATE auth_tokens SET used_at=? WHERE id=? AND used_at IS NULL",
                (conn.ts(now), r["id"]),
            )
            revoked += 1
    return revoked


def consume_token(raw_token: str, purposes, *, connection=None) -> dict | None:
    """Atomically verify and mark a single-use token consumed."""
    if not raw_token or len(raw_token) > 256:
        return None
    allowed = (purposes,) if isinstance(purposes, str) else tuple(purposes)
    digest = hash_token(raw_token)
    conn = connection or db()

    def _consume(c):
        c.lock("auth-token:" + digest)
        row = c.execute(
            "SELECT id, token_hash, user_id, purpose, payload_json, expires_at, used_at, created_at, created_by_user_id "
            "FROM auth_tokens WHERE token_hash=?",
            (digest,),
        ).fetchone()
        if row is None or row["purpose"] not in allowed or row["used_at"] is not None:
            return None
        expires_at = parse_utc(row["expires_at"])
        now = utc_now()
        if expires_at is None or expires_at <= now:
            return None
        c.execute("UPDATE auth_tokens SET used_at=? WHERE id=? AND used_at IS NULL",
                  (c.ts(now), row["id"]))
        return _hydrate_row(row)

    if connection is not None:
        return _consume(conn)
    with conn.transaction():
        return _consume(conn)

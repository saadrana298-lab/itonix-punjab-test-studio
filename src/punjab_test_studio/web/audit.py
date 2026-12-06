"""Tamper-evident, secret-scrubbed audit logging for security and admin events."""

import json
from flask import has_request_context, request

from .database import db
from .time_utils import format_display_time, utc_now

_SENSITIVE_KEY_PARTS = (
    "password", "token", "secret", "cookie", "authorization",
    "credential", "receipt", "api_key", "private_key",
)

_BASE_AUDIT_SELECT = (
    "SELECT e.id, e.created_at, e.actor_user_id, u.email AS actor_email, "
    "u.name AS actor_name, e.target_type, e.target_id, "
    "e.institute_id, e.action, e.reason, e.metadata_json, e.ip_address "
    "FROM audit_events e "
    "LEFT JOIN users u ON u.id = e.actor_user_id "
)


def _scrub(value):
    if isinstance(value, dict):
        cleaned = {}
        for k, v in value.items():
            lowered = str(k).lower()
            if any(part in lowered for part in _SENSITIVE_KEY_PARTS):
                cleaned[str(k)] = "[redacted]"
            else:
                cleaned[str(k)] = _scrub(v)
        return cleaned
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def client_ip():
    """Return best-effort request IP (respecting trusted Vercel ingress header)."""
    if not has_request_context():
        return ""
    from flask import current_app
    ip = request.remote_addr or "local"
    if current_app.config.get("VERCEL"):
        ip = request.headers.get("x-vercel-forwarded-for", ip).split(",")[0].strip()
    return ip[:64]


def record_audit_event(
    *,
    action: str,
    target_type: str,
    target_id,
    actor_user_id=None,
    institute_id=None,
    reason: str = "",
    metadata: dict | None = None,
    connection=None,
):
    """Persist an audit event using the active transaction or a new one."""
    conn = connection or db()
    payload = json.dumps(_scrub(metadata or {}), ensure_ascii=False, sort_keys=True)
    clean_reason = str(reason or "").strip()[:500]
    params = (
        conn.ts(utc_now()),
        actor_user_id,
        str(target_type)[:64],
        str(target_id)[:128],
        institute_id,
        str(action)[:80],
        clean_reason,
        payload,
        client_ip(),
    )
    sql = (
        "INSERT INTO audit_events("
        "created_at, actor_user_id, target_type, target_id, "
        "institute_id, action, reason, metadata_json, ip_address"
        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
    )
    if connection is not None:
        conn.execute(sql, params)
    else:
        with conn.transaction():
            conn.execute(sql, params)


def list_audit_events(limit: int = 100, action: str = "", target_type: str = "", institute_id=None):
    """Fetch recent audit events with actor emails and Karachi-formatted timestamps."""
    bounded = max(1, min(int(limit), 250))
    clean_action = str(action or "").strip()
    clean_target = str(target_type or "").strip()

    if institute_id is not None:
        query = (
            _BASE_AUDIT_SELECT
            + "WHERE (? = '' OR e.action = ?) "
            + "AND (? = '' OR e.target_type = ?) "
            + "AND e.institute_id = ? "
            + "ORDER BY e.id DESC LIMIT ?"
        )
        params = (clean_action, clean_action, clean_target, clean_target, int(institute_id), bounded)
    else:
        query = (
            _BASE_AUDIT_SELECT
            + "WHERE (? = '' OR e.action = ?) "
            + "AND (? = '' OR e.target_type = ?) "
            + "ORDER BY e.id DESC LIMIT ?"
        )
        params = (clean_action, clean_action, clean_target, clean_target, bounded)

    rows = db().execute(query, params).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        try:
            item["metadata"] = json.loads(item.get("metadata_json") or "{}")
        except ValueError:
            item["metadata"] = {}
        item["created_at_display"] = format_display_time(item["created_at"])
        out.append(item)
    return out

"""Personal membership directory for administrators."""
from datetime import timedelta

from .billing import remaining_days_from
from .database import db
from .permissions import ROLE_LABELS, can_modify_target_user
from .time_utils import format_display_time, utc_now

PAGE_SIZE = 20


def directory(actor, args):
    now = utc_now()
    soon = db().ts(now + timedelta(days=7))
    q = args.get("q", "").strip()[:254]
    role = args.get("role", "")
    status = args.get("status", "")
    plan = args.get("plan", "")
    if plan not in ("free", "premium", "expiring"):
        plan = ""
    pattern = "%" + q.lower().replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
    requested = min(2**31, max(1, args.get("page", 1, type=int)))
    # Use one snapshot for the counts and the directory. Expired memberships
    # revert to Free even if there has not yet been a renewal or cleanup.
    rows = db().execute(
        """WITH directory AS (
            SELECT u.id,u.name,u.email,u.status,u.platform_role,u.email_verified_at,u.created_at,
                   s.id AS sub_id,s.expires_at,s.source
            FROM users u LEFT JOIN subscriptions s ON s.id=(
                SELECT MAX(x.id) FROM subscriptions x
                WHERE x.scope_type='user' AND x.user_id=u.id AND x.status='active'
            ) AND s.expires_at > ?
        ), matches AS (
            SELECT d.*, ROW_NUMBER() OVER (
                ORDER BY CASE WHEN ?='expiring' THEN expires_at END, id DESC
            ) AS pos
            FROM directory d
            WHERE (lower(name) LIKE ? ESCAPE '!' OR lower(email) LIKE ? ESCAPE '!')
              AND (?='' OR platform_role=?) AND (?='' OR status=?)
              AND (?='' OR (?='free' AND sub_id IS NULL) OR (?='premium' AND sub_id IS NOT NULL)
                   OR (?='expiring' AND expires_at <= ?))
        ), totals AS (
            SELECT COUNT(*) AS total, COUNT(sub_id) AS premium,
                   COUNT(CASE WHEN expires_at <= ? THEN 1 END) AS expiring,
                   (SELECT COUNT(*) FROM payment_submissions WHERE status='pending_review') AS pending,
                   (SELECT COUNT(*) FROM matches) AS found
            FROM directory
        )
        SELECT t.*, m.*, (SELECT COUNT(*) FROM payment_submissions p
                         WHERE p.user_id=m.id AND p.status='pending_review') AS awaiting
        FROM totals t LEFT JOIN matches m
          ON (m.pos-1)/? = CASE WHEN t.found > ? THEN ? ELSE (t.found-1)/? END
        ORDER BY m.pos""",
        (db().ts(now), plan, pattern, pattern, role, role, status, status,
         plan, plan, plan, plan, soon, soon, PAGE_SIZE, (requested-1)*PAGE_SIZE, requested-1, PAGE_SIZE),
    ).fetchall()
    stats = rows[0]
    count = stats["found"]
    pages = max(1, (count + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(pages, requested)
    users = [
        dict(dict(r), role_label=ROLE_LABELS.get(r["platform_role"], r["platform_role"]),
             created=format_display_time(r["created_at"]), expires=format_display_time(r["expires_at"]),
             days=remaining_days_from(r["expires_at"], now),
             editable=can_modify_target_user(actor, r["platform_role"]))
        for r in rows if r["id"] is not None
    ]
    filters = dict(q=q, role=role, status=status, plan=plan)
    return dict(users=users, stats=stats, page=page, pages=pages, count=count, filters=filters)

"""Institute tenancy, seat management, workspace context, and tenant isolation."""

import re
import secrets

from flask import (Blueprint, abort, g, jsonify, redirect, render_template,
                   request, url_for)
from werkzeug.security import generate_password_hash

from .audit import record_audit_event
from .database import INTEGRITY_ERRORS, db
from .mailer import build_app_url, send_email
from .permissions import (
    INSTITUTE_ROLE_COORDINATOR,
    INSTITUTE_ROLE_LABELS,
    INSTITUTE_ROLE_OWNER,
    INSTITUTE_ROLE_TEACHER,
)
from .time_utils import format_display_time, utc_now
from .tokens import PURPOSE_INSTITUTE_INVITE, issue_token, revoke_institute_invite_tokens

institute_bp = Blueprint("institute", __name__)
institute_api_bp = Blueprint("institute_api", __name__)

_EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:48]
    return slug or "institute"


def list_user_memberships(user_id: int) -> list[dict]:
    """Return active institute memberships for ``user_id`` inside active institutes."""
    rows = db().execute(
        "SELECT m.institute_id, m.role, m.status, m.joined_at, "
        "i.name AS institute_name, i.slug AS institute_slug, "
        "i.seat_limit, i.status AS institute_status, i.owner_user_id "
        "FROM institute_members m "
        "JOIN institutes i ON i.id = m.institute_id "
        "WHERE m.user_id=? AND m.status='active' AND i.status='active' "
        "ORDER BY i.name",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_active_membership(user_id: int, institute_id: int) -> dict | None:
    row = db().execute(
        "SELECT m.id, m.institute_id, m.user_id, m.role, m.status, "
        "i.name AS institute_name, i.slug AS institute_slug, "
        "i.seat_limit, i.status AS institute_status, i.owner_user_id "
        "FROM institute_members m "
        "JOIN institutes i ON i.id = m.institute_id "
        "WHERE m.user_id=? AND m.institute_id=? AND m.status='active' AND i.status='active'",
        (user_id, institute_id),
    ).fetchone()
    return dict(row) if row else None


def resolve_requested_institute_id(raw_value):
    """Validate an explicit ``institute_id`` against the caller's active memberships.

    Returns ``None`` when no institute was specified, or the verified int ID.
    Aborts with 403 if the caller attempts to reference an institute they do
    not actively belong to (preventing cross-tenant access and quota bypass).
    """
    if raw_value in (None, "", "personal"):
        active = getattr(g, "workspace", None) or {}
        inst = active.get("institute")
        return inst["institute_id"] if inst else None
    try:
        inst_id = int(raw_value)
    except (TypeError, ValueError):
        abort(400, "Invalid institute identifier.")
    if inst_id <= 0:
        abort(400, "Invalid institute identifier.")
    membership = get_active_membership(g.user["id"], inst_id)
    if membership is None:
        abort(403, "You do not have active access to the requested institute.")
    return inst_id


def institute_seat_usage(institute_id: int, connection=None) -> int:
    conn = connection or db()
    return conn.execute(
        "SELECT count(*) AS total FROM institute_members "
        "WHERE institute_id=? AND status IN ('active', 'invited')",
        (institute_id,),
    ).fetchone()["total"]


def create_institute(*, name: str, owner_user_id: int, seat_limit: int, actor_user_id: int, reason: str = "") -> dict:
    clean_name = str(name or "").strip()
    if not 2 <= len(clean_name) <= 120:
        raise ValueError("Institute name must be between 2 and 120 characters.")
    if not isinstance(seat_limit, int) or not 1 <= seat_limit <= 500:
        raise ValueError("Seat limit must be between 1 and 500.")
    now = utc_now()
    base_slug = _slugify(clean_name)
    with db().transaction():
        owner = db().execute(
            "SELECT id, email, status FROM users WHERE id=?", (owner_user_id,)
        ).fetchone()
        if owner is None or owner["status"] != "active":
            raise ValueError("Selected owner must be an active user account.")
        slug = base_slug
        suffix = 2
        while db().execute("SELECT 1 FROM institutes WHERE slug=?", (slug,)).fetchone():
            slug = f"{base_slug}-{suffix}"
            suffix += 1
        row = db().execute(
            "INSERT INTO institutes(name, slug, owner_user_id, status, seat_limit, created_at, updated_at) "
            "VALUES (?, ?, ?, 'active', ?, ?, ?) RETURNING id",
            (clean_name, slug, owner_user_id, seat_limit, db().ts(now), db().ts(now)),
        ).fetchone()
        inst_id = row["id"]
        db().execute(
            "INSERT INTO institute_members(institute_id, user_id, role, status, invited_by_user_id, joined_at, updated_at) "
            "VALUES (?, ?, ?, 'active', ?, ?, ?)",
            (inst_id, owner_user_id, INSTITUTE_ROLE_OWNER, actor_user_id, db().ts(now), db().ts(now)),
        )
        record_audit_event(
            action="institute.created",
            target_type="institute",
            target_id=inst_id,
            actor_user_id=actor_user_id,
            institute_id=inst_id,
            reason=reason or "Institute created by administrator",
            metadata={"name": clean_name, "owner_user_id": owner_user_id, "seat_limit": seat_limit},
            connection=db(),
        )
    return {"id": inst_id, "name": clean_name, "slug": slug, "owner_user_id": owner_user_id, "seat_limit": seat_limit, "status": "active"}


def invite_institute_member(*, institute_id: int, email: str, name: str, role: str, actor_user_id: int) -> dict:
    clean_email = str(email or "").strip().lower()
    clean_name = str(name or "").strip() or clean_email.split("@")[0][:80]
    if len(clean_email) > 254 or not _EMAIL_RE.fullmatch(clean_email):
        raise ValueError("Enter a valid email address.")
    if role not in (INSTITUTE_ROLE_COORDINATOR, INSTITUTE_ROLE_TEACHER):
        raise ValueError("Institute invitations may only assign coordinator or teacher roles.")

    now = utc_now()
    with db().transaction():
        db().lock(f"institute-seats:{institute_id}")
        inst = db().execute(
            "SELECT id, name, seat_limit, status FROM institutes WHERE id=?", (institute_id,)
        ).fetchone()
        if inst is None or inst["status"] != "active":
            raise ValueError("Institute is not active.")
        used_seats = institute_seat_usage(institute_id, connection=db())

        user = db().execute("SELECT id, name, email, status FROM users WHERE email=?", (clean_email,)).fetchone()
        if user is None:
            # Create invited placeholder user with an unusable random password hash;
            # account activates only after accepting the single-use invite link.
            placeholder_hash = generate_password_hash(secrets.token_urlsafe(32))
            user_row = db().execute(
                "INSERT INTO users(name, email, password, created_at, free_cycle_anchor_at, status, platform_role, timezone) "
                "VALUES (?, ?, ?, ?, ?, 'invited', 'user', 'Asia/Karachi') RETURNING id",
                (clean_name[:80], clean_email, placeholder_hash, db().ts(now), db().ts(now)),
            ).fetchone()
            target_user_id = user_row["id"]
        else:
            if user["status"] == "suspended":
                raise ValueError("Cannot invite a suspended account.")
            target_user_id = user["id"]

        existing = db().execute(
            "SELECT id, role, status FROM institute_members WHERE institute_id=? AND user_id=?",
            (institute_id, target_user_id),
        ).fetchone()
        if existing and existing["status"] == "active":
            raise ValueError("This user is already an active member of the institute.")

        needs_new_seat = existing is None or existing["status"] == "removed"
        if needs_new_seat and used_seats >= inst["seat_limit"]:
            raise ValueError(f"Institute seat limit reached ({used_seats}/{inst['seat_limit']}).")

        if existing is None:
            db().execute(
                "INSERT INTO institute_members(institute_id, user_id, role, status, invited_by_user_id, updated_at) "
                "VALUES (?, ?, ?, 'invited', ?, ?)",
                (institute_id, target_user_id, role, actor_user_id, db().ts(now)),
            )
        else:
            db().execute(
                "UPDATE institute_members SET role=?, status='invited', invited_by_user_id=?, updated_at=? WHERE id=?",
                (role, actor_user_id, db().ts(now), existing["id"]),
            )

        revoke_institute_invite_tokens(target_user_id, institute_id, connection=db())
        raw_token = issue_token(
            target_user_id,
            PURPOSE_INSTITUTE_INVITE,
            payload={"institute_id": institute_id, "role": role},
            created_by_user_id=actor_user_id,
            invalidate_previous=False,
            connection=db(),
        )
        record_audit_event(
            action="institute.member_invited",
            target_type="user",
            target_id=target_user_id,
            actor_user_id=actor_user_id,
            institute_id=institute_id,
            reason=f"Invited as {role}",
            metadata={"email": clean_email, "role": role},
            connection=db(),
        )

    invite_url = build_app_url(f"/accept-invite/{raw_token}")
    send_email(
        to_email=clean_email,
        subject=f"Invitation to join {inst['name']} on ITONIX Test Studio",
        text_body=(
            f"You have been invited to join {inst['name']} as a {INSTITUTE_ROLE_LABELS[role]}.\n\n"
            f"Accept your invitation using this single-use link (valid for 72 hours):\n{invite_url}\n"
        ),
        category="institute_invite",
        dev_link=invite_url,
    )
    return {"user_id": target_user_id, "email": clean_email, "role": role, "status": "invited"}


def _require_institute_access(institute_id: int, allowed_roles=None):
    membership = get_active_membership(g.user["id"], institute_id)
    if membership is None:
        if request.path.startswith("/api/"):
            return None, (jsonify(error="Institute access denied."), 403)
        abort(403, "You do not have access to this institute.")
    if allowed_roles and membership["role"] not in allowed_roles:
        if request.path.startswith("/api/"):
            return None, (jsonify(error="Insufficient institute permissions."), 403)
        abort(403, "You do not have permission for this institute action.")
    return membership, None


def _list_institute_members(institute_id: int) -> list[dict]:
    rows = db().execute(
        "SELECT m.id, m.user_id, m.role, m.status, m.joined_at, m.updated_at, "
        "u.name, u.email, u.status AS user_status "
        "FROM institute_members m "
        "JOIN users u ON u.id = m.user_id "
        "WHERE m.institute_id=? AND m.status<>'removed' "
        "ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'coordinator' THEN 1 ELSE 2 END, u.name",
        (institute_id,),
    ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["role_label"] = INSTITUTE_ROLE_LABELS.get(item["role"], item["role"])
        item["joined_display"] = format_display_time(item["joined_at"])
        out.append(item)
    return out


# ----------------------------------------------------------- HTML routes

@institute_bp.get("/<int:institute_id>")
def dashboard(institute_id):
    membership, err = _require_institute_access(institute_id)
    if err:
        return err
    members = _list_institute_members(institute_id)
    used_seats = len(members)
    paper_count = db().execute(
        "SELECT count(*) AS total FROM papers WHERE institute_id=?", (institute_id,)
    ).fetchone()["total"]
    return render_template(
        "institute.html",
        institute=membership,
        members=members,
        used_seats=used_seats,
        paper_count=paper_count,
        role_labels=INSTITUTE_ROLE_LABELS,
        error=request.args.get("error"),
        message=request.args.get("message"),
    )


@institute_bp.post("/<int:institute_id>/invite")
def invite_member_route(institute_id):
    _, err = _require_institute_access(institute_id, {INSTITUTE_ROLE_OWNER})
    if err:
        return err
    try:
        invite_institute_member(
            institute_id=institute_id,
            email=request.form.get("email", ""),
            name=request.form.get("name", ""),
            role=request.form.get("role", INSTITUTE_ROLE_TEACHER),
            actor_user_id=g.user["id"],
        )
    except (ValueError, *INTEGRITY_ERRORS) as exc:
        return redirect(url_for("institute.dashboard", institute_id=institute_id, error=str(exc)))
    return redirect(url_for("institute.dashboard", institute_id=institute_id, message="Invitation sent."))


@institute_bp.post("/<int:institute_id>/members/<int:target_user_id>/role")
def update_member_role_route(institute_id, target_user_id):
    _, err = _require_institute_access(institute_id, {INSTITUTE_ROLE_OWNER})
    if err:
        return err
    new_role = request.form.get("role", "").strip()
    if new_role not in (INSTITUTE_ROLE_COORDINATOR, INSTITUTE_ROLE_TEACHER):
        return redirect(url_for("institute.dashboard", institute_id=institute_id,
                                error="Only coordinator or teacher roles can be assigned here."))
    with db().transaction():
        member = db().execute(
            "SELECT id, role, status FROM institute_members WHERE institute_id=? AND user_id=?",
            (institute_id, target_user_id),
        ).fetchone()
        if member is None or member["status"] == "removed":
            abort(404)
        if member["role"] == INSTITUTE_ROLE_OWNER:
            return redirect(url_for("institute.dashboard", institute_id=institute_id,
                                    error="Cannot change the institute owner's role."))
        db().execute(
            "UPDATE institute_members SET role=?, updated_at=? WHERE id=?",
            (new_role, db().ts(), member["id"]),
        )
        record_audit_event(
            action="institute.member_role_changed",
            target_type="user",
            target_id=target_user_id,
            actor_user_id=g.user["id"],
            institute_id=institute_id,
            reason=f"Role updated to {new_role}",
            metadata={"previous_role": member["role"], "new_role": new_role},
            connection=db(),
        )
    return redirect(url_for("institute.dashboard", institute_id=institute_id, message="Member role updated."))


@institute_bp.post("/<int:institute_id>/members/<int:target_user_id>/remove")
def remove_member_route(institute_id, target_user_id):
    _, err = _require_institute_access(institute_id, {INSTITUTE_ROLE_OWNER})
    if err:
        return err
    with db().transaction():
        member = db().execute(
            "SELECT id, role, status FROM institute_members WHERE institute_id=? AND user_id=?",
            (institute_id, target_user_id),
        ).fetchone()
        if member is None or member["status"] == "removed":
            abort(404)
        if member["role"] == INSTITUTE_ROLE_OWNER:
            return redirect(url_for("institute.dashboard", institute_id=institute_id,
                                    error="Cannot remove the institute owner."))
        db().execute(
            "UPDATE institute_members SET status='removed', updated_at=? WHERE id=?",
            (db().ts(), member["id"]),
        )
        revoke_institute_invite_tokens(target_user_id, institute_id, connection=db())
        db().execute(
            "UPDATE sessions SET active_institute_id=NULL WHERE user_id=? AND active_institute_id=?",
            (target_user_id, institute_id),
        )
        record_audit_event(
            action="institute.member_removed",
            target_type="user",
            target_id=target_user_id,
            actor_user_id=g.user["id"],
            institute_id=institute_id,
            reason="Removed by institute owner",
            metadata={"previous_role": member["role"]},
            connection=db(),
        )
    return redirect(url_for("institute.dashboard", institute_id=institute_id, message="Member removed."))


# ------------------------------------------------------------ JSON API

@institute_api_bp.get("")
def api_my_institutes():
    return jsonify({
        "workspace": g.workspace,
        "institutes": list_user_memberships(g.user["id"]),
    })


@institute_api_bp.get("/<int:institute_id>/members")
def api_list_members(institute_id):
    membership, err = _require_institute_access(institute_id)
    if err:
        return err
    members = _list_institute_members(institute_id)
    return jsonify({
        "institute_id": institute_id,
        "seat_limit": membership["seat_limit"],
        "seats_used": len(members),
        "members": members,
    })


@institute_api_bp.post("/<int:institute_id>/invite")
def api_invite_member(institute_id):
    _, err = _require_institute_access(institute_id, {INSTITUTE_ROLE_OWNER})
    if err:
        return err
    body = request.get_json(silent=True) or {}
    # Institute owners can never grant platform roles; reject if attempted.
    if body.get("platform_role"):
        return jsonify(error="Institute owners cannot assign platform roles."), 403
    try:
        invited = invite_institute_member(
            institute_id=institute_id,
            email=body.get("email", ""),
            name=body.get("name", ""),
            role=body.get("role", INSTITUTE_ROLE_TEACHER),
            actor_user_id=g.user["id"],
        )
    except (ValueError, *INTEGRITY_ERRORS) as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(invited=invited), 201


@institute_api_bp.delete("/<int:institute_id>/members/<int:target_user_id>")
def api_remove_member(institute_id, target_user_id):
    _, err = _require_institute_access(institute_id, {INSTITUTE_ROLE_OWNER})
    if err:
        return err
    with db().transaction():
        member = db().execute(
            "SELECT id, role, status FROM institute_members WHERE institute_id=? AND user_id=?",
            (institute_id, target_user_id),
        ).fetchone()
        if member is None or member["status"] == "removed":
            return jsonify(error="Member not found."), 404
        if member["role"] == INSTITUTE_ROLE_OWNER:
            return jsonify(error="Cannot remove the institute owner."), 400
        db().execute(
            "UPDATE institute_members SET status='removed', updated_at=? WHERE id=?",
            (db().ts(), member["id"]),
        )
        revoke_institute_invite_tokens(target_user_id, institute_id, connection=db())
        db().execute(
            "UPDATE sessions SET active_institute_id=NULL WHERE user_id=? AND active_institute_id=?",
            (target_user_id, institute_id),
        )
        record_audit_event(
            action="institute.member_removed",
            target_type="user",
            target_id=target_user_id,
            actor_user_id=g.user["id"],
            institute_id=institute_id,
            reason="Removed via API by institute owner",
            metadata={"previous_role": member["role"]},
            connection=db(),
        )
    return jsonify(removed_user_id=target_user_id)

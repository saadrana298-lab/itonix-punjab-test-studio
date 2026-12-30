"""Role-based Administration Panel — users, institutes, audit, books, questions."""

from pathlib import Path
import re
import secrets

from flask import (Blueprint, abort, current_app, g, jsonify, redirect,
                   render_template, request, send_file, url_for)
from werkzeug.security import generate_password_hash

from ..core import (add_book, add_question, add_questions_bulk,
                    books_summary, delete_book, delete_question,
                    import_books_from_folder, list_books,
                    read_custom_questions, subjects_of)
from ..core.constants import LEVEL_LABELS, LEVEL_ORDER
from .audit import list_audit_events, record_audit_event
from .auth import revoke_all_user_sessions
from .billing import (
    DuplicateApprovalError,
    approve_payment_submission,
    get_billing_settings,
    get_plans,
    grant_complimentary_membership,
    list_active_subscriptions,
    list_admin_payments,
    reject_or_clarify_payment,
    revoke_subscription,
    update_billing_settings,
    update_plan_config,
)
from .database import INTEGRITY_ERRORS, db
from .drive_sync import (
    DriveSyncError,
    configured_drive_folder_id,
    list_library_books,
    list_sync_runs,
    review_library_book,
    run_sync_step,
    start_sync_run,
)
from .institutes import create_institute
from .questions_bank import (
    approve_selected_drafts,
    create_structured_question,
    list_structured_questions,
    review_structured_question,
)
from .member_admin import directory
from .mailer import build_app_url, is_dev_outbox_allowed, send_email
from .permissions import (
    ADMIN_PANEL_ROLES,
    BILLING_ADMIN_ROLES,
    CONTENT_ADMIN_ROLES,
    PLATFORM_ROLES,
    ROLE_LABELS,
    ROLE_USER,
    USER_ADMIN_ROLES,
    assignable_roles_for,
    can_modify_target_user,
    ensure_remaining_active_admin,
    has_platform_role,
)
from .time_utils import format_display_time, utc_now
from .tokens import PURPOSE_ADMIN_INVITE, issue_token

admin_bp = Blueprint("admin", __name__)
admin_api_bp = Blueprint("admin_api", __name__)

_EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def _base():
    return current_app.config.get("BOOKS_PATH")


@admin_bp.before_request
def _guard_page():
    if not g.user:
        return redirect(url_for("auth.signin"))
    if not has_platform_role(g.user, ADMIN_PANEL_ROLES):
        abort(403, "Platform administrator or reviewer role required.")
    return None


@admin_api_bp.before_request
def _guard_api():
    if not g.user:
        return jsonify({"error": "Sign in required."}), 401
    if not has_platform_role(g.user, ADMIN_PANEL_ROLES):
        return jsonify({"error": "Platform administrator or reviewer role required."}), 403
    return None


def _require_role_html(roles):
    if not has_platform_role(g.user, roles):
        abort(403, "Your role does not permit access to this admin section.")


def _require_role_api(roles):
    if not has_platform_role(g.user, roles):
        return jsonify({"error": "Insufficient platform role permissions."}), 403
    return None


# ------------------------------------------------ Core user/institute helpers

def _search_users(query="", role="", status=""):
    q = (query or "").strip().lower()
    like = f"%{q}%"
    clean_role = (role or "").strip()
    clean_status = (status or "").strip()
    rows = db().execute(
        "SELECT id, name, email, status, platform_role, email_verified_at, created_at "
        "FROM users "
        "WHERE (? = '' OR lower(name) LIKE ? OR lower(email) LIKE ?) "
        "AND (? = '' OR platform_role = ?) "
        "AND (? = '' OR status = ?) "
        "ORDER BY id DESC LIMIT 200",
        (q, like, like, clean_role, clean_role, clean_status, clean_status),
    ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["role_label"] = ROLE_LABELS.get(item["platform_role"], item["platform_role"])
        item["created_display"] = format_display_time(item["created_at"])
        item["verified"] = item["email_verified_at"] is not None
        out.append(item)
    return out


def _invites_ready():
    cfg = current_app.config
    return bool(cfg.get("TESTING") or is_dev_outbox_allowed()
                or (cfg.get("MAIL_PROVIDER") == "smtp" and cfg.get("SMTP_HOST")))


def _invite_platform_user(*, name: str, email: str, role: str, reason: str, actor):
    if not _invites_ready():
        raise ValueError("Email invitations require mail setup. Share the registration link instead.")
    clean_name = str(name or "").strip()
    clean_email = str(email or "").strip().lower()
    clean_role = str(role or ROLE_USER).strip()
    if not 2 <= len(clean_name) <= 80:
        raise ValueError("Name must be between 2 and 80 characters.")
    if len(clean_email) > 254 or not _EMAIL_RE.fullmatch(clean_email):
        raise ValueError("Enter a valid email address.")
    if clean_role not in assignable_roles_for(actor):
        raise ValueError("You are not authorized to assign that platform role.")

    now = utc_now()
    with db().transaction():
        existing = db().execute("SELECT id FROM users WHERE email=?", (clean_email,)).fetchone()
        if existing is not None:
            raise ValueError("An account with this email address already exists.")
        placeholder_hash = generate_password_hash(secrets.token_urlsafe(32))
        row = db().execute(
            "INSERT INTO users(name, email, password, created_at, free_cycle_anchor_at, status, platform_role, timezone) "
            "VALUES (?, ?, ?, ?, ?, 'invited', ?, 'Asia/Karachi') RETURNING id",
            (clean_name, clean_email, placeholder_hash, db().ts(now), db().ts(now), clean_role),
        ).fetchone()
        new_user_id = row["id"]
        raw_token = issue_token(
            new_user_id,
            PURPOSE_ADMIN_INVITE,
            payload={"platform_role": clean_role},
            created_by_user_id=actor["id"],
            connection=db(),
        )
        record_audit_event(
            action="admin.user_invited",
            target_type="user",
            target_id=new_user_id,
            actor_user_id=actor["id"],
            reason=reason or f"Invited as {clean_role}",
            metadata={"email": clean_email, "role": clean_role},
            connection=db(),
        )

    invite_url = build_app_url(f"/accept-invite/{raw_token}")
    send_email(
        to_email=clean_email,
        subject="You are invited to ITONIX Test Studio",
        text_body=(
            f"Hello {clean_name},\n\n"
            f"An administrator invited you to ITONIX Test Studio ({ROLE_LABELS.get(clean_role, clean_role)}).\n\n"
            f"Complete your account setup with this single-use link (valid for 72 hours):\n{invite_url}\n"
        ),
        category="admin_invite",
        dev_link=invite_url,
    )
    return {"id": new_user_id, "name": clean_name, "email": clean_email, "platform_role": clean_role, "status": "invited"}


def _change_user_role(*, target_user_id: int, new_role: str, reason: str, actor):
    if new_role not in PLATFORM_ROLES:
        raise ValueError("Invalid platform role.")
    clean_reason = str(reason or "").strip()
    if len(clean_reason) < 3:
        raise ValueError("Provide a short reason for changing a user's role.")
    with db().transaction():
        target = db().execute(
            "SELECT id, email, status, platform_role FROM users WHERE id=?", (target_user_id,)
        ).fetchone()
        if target is None:
            raise KeyError(target_user_id)
        if not can_modify_target_user(actor, target["platform_role"], new_role=new_role):
            raise PermissionError("You are not authorized to assign or change this role.")
        if target["platform_role"] != new_role:
            if target["status"] == "active" and new_role not in USER_ADMIN_ROLES:
                ensure_remaining_active_admin(
                    db(), excluding_user_id=target["id"], target_current_role=target["platform_role"]
                )
            elif target["status"] == "active" and target["platform_role"] == "super_admin" and new_role != "super_admin":
                ensure_remaining_active_admin(
                    db(), excluding_user_id=target["id"], target_current_role=target["platform_role"]
                )
            db().execute("UPDATE users SET platform_role=? WHERE id=?", (new_role, target["id"]))
            record_audit_event(
                action="admin.user_role_changed",
                target_type="user",
                target_id=target["id"],
                actor_user_id=actor["id"],
                reason=clean_reason,
                metadata={"previous_role": target["platform_role"], "new_role": new_role},
                connection=db(),
            )
    return {"id": target_user_id, "platform_role": new_role}


def _change_user_status(*, target_user_id: int, new_status: str, reason: str, actor):
    if new_status not in ("active", "suspended"):
        raise ValueError("Status must be 'active' or 'suspended'.")
    clean_reason = str(reason or "").strip()
    if len(clean_reason) < 3:
        raise ValueError("Provide a short reason for this account status change.")
    with db().transaction():
        target = db().execute(
            "SELECT id, email, status, platform_role FROM users WHERE id=?", (target_user_id,)
        ).fetchone()
        if target is None:
            raise KeyError(target_user_id)
        if not can_modify_target_user(actor, target["platform_role"]):
            raise PermissionError("You are not authorized to modify this account.")
        if target["status"] == "invited" and new_status == "active":
            raise ValueError("Invited accounts activate when the user completes their setup link.")
        if new_status == "suspended" and target["status"] == "active":
            ensure_remaining_active_admin(
                db(), excluding_user_id=target["id"], target_current_role=target["platform_role"]
            )
            revoke_all_user_sessions(target["id"], connection=db())
        db().execute("UPDATE users SET status=? WHERE id=?", (new_status, target["id"]))
        record_audit_event(
            action="admin.user_suspended" if new_status == "suspended" else "admin.user_reactivated",
            target_type="user",
            target_id=target["id"],
            actor_user_id=actor["id"],
            reason=clean_reason,
            metadata={"previous_status": target["status"], "new_status": new_status},
            connection=db(),
        )
    return {"id": target_user_id, "status": new_status}


def _list_all_institutes():
    rows = db().execute(
        "SELECT i.id, i.name, i.slug, i.owner_user_id, i.status, i.seat_limit, i.created_at, "
        "u.email AS owner_email, u.name AS owner_name, "
        "(SELECT count(*) FROM institute_members m WHERE m.institute_id=i.id AND m.status IN ('active', 'invited')) AS seats_used "
        "FROM institutes i JOIN users u ON u.id = i.owner_user_id "
        "ORDER BY i.id DESC"
    ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["created_display"] = format_display_time(item["created_at"])
        out.append(item)
    return out


# ------------------------------------------------------------- HTML pages

@admin_bp.get("/")
def dashboard():
    if has_platform_role(g.user, USER_ADMIN_ROLES):
        return users_page()
    stats = {
        "users_total": db().execute("SELECT count(*) AS total FROM users").fetchone()["total"],
        "users_suspended": db().execute("SELECT count(*) AS total FROM users WHERE status='suspended'").fetchone()["total"],
        "institutes_total": db().execute("SELECT count(*) AS total FROM institutes").fetchone()["total"],
        "audit_total": db().execute("SELECT count(*) AS total FROM audit_events").fetchone()["total"],
        "pending_payments": db().execute("SELECT count(*) AS total FROM payment_submissions WHERE status='pending_review'").fetchone()["total"],
    }
    return render_template(
        "admin/dashboard.html",
        summary=books_summary(_base()),
        stats=stats,
        can_manage_users=has_platform_role(g.user, USER_ADMIN_ROLES),
        can_manage_content=has_platform_role(g.user, CONTENT_ADMIN_ROLES),
        can_review_billing=has_platform_role(g.user, BILLING_ADMIN_ROLES),
    )


@admin_bp.get("/users")
def users_page():
    _require_role_html(USER_ADMIN_ROLES)
    return render_template(
        "admin/users.html",
        **directory(g.user, request.args),
        invite_ready=_invites_ready(),
        platform_roles=PLATFORM_ROLES,
        assignable_roles=assignable_roles_for(g.user),
        role_labels=ROLE_LABELS,
        message=request.args.get("message"),
        error=request.args.get("error"),
    )


def _back_to_users(**feedback):
    filters = {k: request.args[k] for k in ("page", "q", "role", "status", "plan") if request.args.get(k)}
    return redirect(url_for("admin.users_page", **filters, **feedback))


@admin_bp.post("/users/<int:target_user_id>/membership")
def user_membership(target_user_id):
    _require_role_html(USER_ADMIN_ROLES)
    target = db().execute("SELECT platform_role FROM users WHERE id=?", (target_user_id,)).fetchone()
    if target is None:
        abort(404)
    if not can_modify_target_user(g.user, target["platform_role"]):
        abort(403)
    action = request.form.get("action")
    expected = request.form.get("subscription_id", type=int)
    reason = request.form.get("reason", "").strip()
    if expected is None or not 0 <= expected < 2**63 or not 3 <= len(reason) <= 200:
        return _back_to_users(error="Check the membership and enter a reason (3–200 characters).")
    try:
        if action == "revoke" and expected:
            revoke_subscription(expected, actor=g.user, reason=reason, expected_user_id=target_user_id)
            message = "Premium ended. The account is now on Free."
        elif (action == "grant" and not expected) or (action == "extend" and expected):
            grant_complimentary_membership(
                scope_type="user", target_id=target_user_id, plan_code="premium_teacher",
                actor=g.user, reason=reason, duration_days=30, expected_subscription_id=expected,
            )
            message = "Premium extended by 30 days." if expected else "Premium activated for 30 days."
        else:
            return _back_to_users(error="Invalid membership action.")
    except KeyError:
        abort(404)
    except ValueError as exc:
        return _back_to_users(error=str(exc))
    return _back_to_users(message=message)


@admin_bp.post("/users/invite")
def users_invite_page():
    _require_role_html(USER_ADMIN_ROLES)
    try:
        _invite_platform_user(
            name=request.form.get("name", ""),
            email=request.form.get("email", ""),
            role=request.form.get("role", ROLE_USER),
            reason=request.form.get("reason", ""),
            actor=g.user,
        )
    except (ValueError, *INTEGRITY_ERRORS) as exc:
        return _back_to_users(error=str(exc))
    return _back_to_users(message="Invitation link issued.")


@admin_bp.post("/users/<int:target_user_id>/role")
def users_role_page(target_user_id):
    _require_role_html(USER_ADMIN_ROLES)
    try:
        _change_user_role(
            target_user_id=target_user_id,
            new_role=request.form.get("role", ""),
            reason=request.form.get("reason", ""),
            actor=g.user,
        )
    except KeyError:
        abort(404)
    except PermissionError as exc:
        abort(403, str(exc))
    except ValueError as exc:
        return _back_to_users(error=str(exc))
    return _back_to_users(message="User role updated.")


@admin_bp.post("/users/<int:target_user_id>/status")
def users_status_page(target_user_id):
    _require_role_html(USER_ADMIN_ROLES)
    try:
        _change_user_status(
            target_user_id=target_user_id,
            new_status=request.form.get("status", ""),
            reason=request.form.get("reason", ""),
            actor=g.user,
        )
    except KeyError:
        abort(404)
    except PermissionError as exc:
        abort(403, str(exc))
    except ValueError as exc:
        return _back_to_users(error=str(exc))
    return _back_to_users(message="User status updated.")


@admin_bp.get("/institutes")
def institutes_page():
    _require_role_html(USER_ADMIN_ROLES)
    return render_template(
        "admin/institutes.html",
        institutes=_list_all_institutes(),
        message=request.args.get("message"),
        error=request.args.get("error"),
    )


@admin_bp.post("/institutes")
def institutes_create_page():
    _require_role_html(USER_ADMIN_ROLES)
    owner_email = (request.form.get("owner_email") or "").strip().lower()
    owner = db().execute("SELECT id FROM users WHERE email=?", (owner_email,)).fetchone()
    if owner is None:
        return redirect(url_for("admin.institutes_page", error="Owner account not found for that email."))
    try:
        seats = int(request.form.get("seat_limit") or "5")
        create_institute(
            name=request.form.get("name", ""),
            owner_user_id=owner["id"],
            seat_limit=seats,
            actor_user_id=g.user["id"],
            reason=request.form.get("reason", ""),
        )
    except ValueError as exc:
        return redirect(url_for("admin.institutes_page", error=str(exc)))
    return redirect(url_for("admin.institutes_page", message="Institute created."))


@admin_bp.post("/institutes/<int:inst_id>/update")
def institutes_update_page(inst_id):
    _require_role_html(USER_ADMIN_ROLES)
    status = (request.form.get("status") or "active").strip()
    reason = (request.form.get("reason") or "").strip()
    if status not in ("active", "suspended"):
        return redirect(url_for("admin.institutes_page", error="Invalid institute status."))
    if len(reason) < 3:
        return redirect(url_for("admin.institutes_page", error="Provide a reason for updating an institute."))
    try:
        seat_limit = int(request.form.get("seat_limit") or "5")
    except ValueError:
        return redirect(url_for("admin.institutes_page", error="Seat limit must be a whole number."))
    if not 1 <= seat_limit <= 500:
        return redirect(url_for("admin.institutes_page", error="Seat limit must be between 1 and 500."))
    with db().transaction():
        inst = db().execute("SELECT id, seat_limit, status FROM institutes WHERE id=?", (inst_id,)).fetchone()
        if inst is None:
            abort(404)
        db().execute(
            "UPDATE institutes SET seat_limit=?, status=?, updated_at=? WHERE id=?",
            (seat_limit, status, db().ts(), inst_id),
        )
        if status == "suspended":
            db().execute("UPDATE sessions SET active_institute_id=NULL WHERE active_institute_id=?", (inst_id,))
        record_audit_event(
            action="admin.institute_updated",
            target_type="institute",
            target_id=inst_id,
            actor_user_id=g.user["id"],
            institute_id=inst_id,
            reason=reason,
            metadata={"previous_status": inst["status"], "new_status": status,
                      "previous_seat_limit": inst["seat_limit"], "new_seat_limit": seat_limit},
            connection=db(),
        )
    return redirect(url_for("admin.institutes_page", message="Institute updated."))


@admin_bp.get("/audit")
def audit_page():
    _require_role_html(USER_ADMIN_ROLES)
    action = request.args.get("action", "")
    target_type = request.args.get("target_type", "")
    events = list_audit_events(limit=150, action=action, target_type=target_type)
    return render_template(
        "admin/audit.html",
        events=events,
        action_filter=action,
        target_filter=target_type,
    )


# ----------------------------------------- Billing & subscriptions (HTML)

@admin_bp.get("/billing")
def billing_page():
    _require_role_html(BILLING_ADMIN_ROLES)
    status_filter = request.args.get("status", "")
    return render_template(
        "admin/billing.html",
        plans=get_plans(),
        settings=get_billing_settings(),
        payments=list_admin_payments(status_filter),
        subscriptions=list_active_subscriptions(),
        institutes=_list_all_institutes(),
        status_filter=status_filter,
        can_configure_billing=has_platform_role(g.user, USER_ADMIN_ROLES),
        message=request.args.get("message"),
        error=request.args.get("error"),
    )


@admin_bp.post("/billing/settings")
def billing_settings_page():
    _require_role_html(USER_ADMIN_ROLES)
    try:
        update_billing_settings(
            payment_instructions=request.form.get("payment_instructions", ""),
            support_contact=request.form.get("support_contact", ""),
            checkout_enabled=request.form.get("checkout_enabled") == "1",
            actor=g.user,
            reason=request.form.get("reason", ""),
        )
    except ValueError as exc:
        return redirect(url_for("admin.billing_page", error=str(exc)))
    return redirect(url_for("admin.billing_page", message="Billing settings saved."))


@admin_bp.post("/billing/plans/<code_name>")
def billing_plan_page(code_name):
    _require_role_html(USER_ADMIN_ROLES)
    seats_raw = (request.form.get("default_seat_limit") or "").strip()
    default_seats = int(seats_raw) if seats_raw.isdigit() else None
    try:
        update_plan_config(
            code=code_name,
            price_major=request.form.get("price_major", ""),
            currency=request.form.get("currency", "PKR"),
            billing_enabled=request.form.get("billing_enabled") == "1",
            default_seat_limit=default_seats,
            actor=g.user,
            reason=request.form.get("reason", ""),
        )
    except ValueError as exc:
        return redirect(url_for("admin.billing_page", error=str(exc)))
    return redirect(url_for("admin.billing_page", message=f"Plan {code_name} updated."))


@admin_bp.post("/billing/payments/<int:submission_id>/approve")
def billing_approve_page(submission_id):
    _require_role_html(BILLING_ADMIN_ROLES)
    try:
        res = approve_payment_submission(
            submission_id,
            reviewer=g.user,
            reason=request.form.get("reason", ""),
        )
    except KeyError:
        abort(404)
    except (ValueError, DuplicateApprovalError) as exc:
        return redirect(url_for("admin.billing_page", error=str(exc)))
    return redirect(url_for("admin.billing_page", message=f"Payment approved ({res['acknowledgement_no']})."))


@admin_bp.post("/billing/payments/<int:submission_id>/decision")
def billing_decision_page(submission_id):
    _require_role_html(BILLING_ADMIN_ROLES)
    try:
        reject_or_clarify_payment(
            submission_id,
            reviewer=g.user,
            decision=request.form.get("decision", ""),
            reason=request.form.get("reason", ""),
        )
    except KeyError:
        abort(404)
    except (ValueError, DuplicateApprovalError) as exc:
        return redirect(url_for("admin.billing_page", error=str(exc)))
    return redirect(url_for("admin.billing_page", message="Payment review updated."))


@admin_bp.post("/billing/subscriptions/complimentary")
def billing_complimentary_page():
    _require_role_html(USER_ADMIN_ROLES)
    scope_type = (request.form.get("scope_type") or "user").strip()
    try:
        duration_days = int(request.form.get("duration_days") or "30")
        seats_raw = (request.form.get("seat_limit") or "").strip()
        seat_limit = int(seats_raw) if seats_raw.isdigit() else None
        if scope_type == "user":
            email = (request.form.get("target_email") or "").strip().lower()
            user = db().execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
            if user is None:
                raise ValueError("User not found for that email address.")
            grant_complimentary_membership(
                scope_type="user", target_id=user["id"], plan_code="premium_teacher",
                actor=g.user, reason=request.form.get("reason", ""), duration_days=duration_days,
            )
        else:
            inst_id = int(request.form.get("institute_id") or "0")
            grant_complimentary_membership(
                scope_type="institute", target_id=inst_id, plan_code="institute",
                actor=g.user, reason=request.form.get("reason", ""),
                duration_days=duration_days, seat_limit=seat_limit,
            )
    except (KeyError, ValueError) as exc:
        return redirect(url_for("admin.billing_page", error=str(exc)))
    return redirect(url_for("admin.billing_page", message="Complimentary membership granted."))


@admin_bp.post("/billing/subscriptions/<int:sub_id>/revoke")
def billing_revoke_page(sub_id):
    _require_role_html(USER_ADMIN_ROLES)
    try:
        revoke_subscription(sub_id, actor=g.user, reason=request.form.get("reason", ""))
    except KeyError:
        abort(404)
    except ValueError as exc:
        return redirect(url_for("admin.billing_page", error=str(exc)))
    return redirect(url_for("admin.billing_page", message="Subscription revoked."))


@admin_bp.get("/books")
def books():
    _require_role_html(CONTENT_ADMIN_ROLES)
    items = list_books(_base())
    level = request.args.get("level", "")
    query = (request.args.get("q") or "").lower()
    if level:
        items = [i for i in items if i.get("level") == level]
    if query:
        items = [i for i in items if query in
                 (i.get("title", "") + " " + i.get("file", "")).lower()]
    return render_template(
        "admin/books.html", books=items, levels=LEVEL_ORDER,
        labels=LEVEL_LABELS, level=level, query=query,
        summary=books_summary(_base()),
        imported=request.args.get("imported", type=int),
        skipped=request.args.get("skipped", type=int))


@admin_bp.post("/books/upload")
def books_upload():
    _require_role_html(CONTENT_ADMIN_ROLES)
    upload = request.files.get("pdf")
    file_bytes = filename = None
    if upload and upload.filename:
        if not upload.filename.lower().endswith(".pdf"):
            abort(400, "Only PDF book files are accepted.")
        file_bytes = upload.read()
        if not file_bytes.startswith(b"%PDF-"):
            abort(400, "Invalid PDF file signature.")
        filename = upload.filename
    meta = {name: request.form.get(name, "") for name in
            ("title", "level", "subject", "author", "publisher",
             "edition", "year", "medium", "chapters")}
    if not meta["title"] and filename:
        meta["title"] = Path(filename).stem.replace(
            "-", " ").replace("_", " ").title()
    try:
        book = add_book(meta, file_bytes=file_bytes, filename=filename, base=_base())
    except ValueError as exc:
        abort(400, str(exc))
    record_audit_event(
        action="admin.book_added", target_type="book", target_id=book["id"],
        actor_user_id=g.user["id"], metadata={"title": book["title"]})
    return redirect(url_for("admin.books"))


@admin_bp.post("/books/import")
def books_import():
    _require_role_html(CONTENT_ADMIN_ROLES)
    if not current_app.config.get("ALLOW_LOCAL_IMPORT"):
        abort(403)
    folder = request.form.get("folder", "").strip()
    try:
        result = import_books_from_folder(folder, _base())
    except ValueError as exc:
        abort(400, str(exc))
    return redirect(url_for(
        "admin.books", imported=result["copied"],
        skipped=result["skipped"]))


@admin_bp.post("/books/<book_id>/delete")
def books_delete(book_id):
    _require_role_html(CONTENT_ADMIN_ROLES)
    try:
        delete_book(book_id, _base())
    except KeyError:
        abort(404)
    record_audit_event(
        action="admin.book_deleted", target_type="book", target_id=book_id,
        actor_user_id=g.user["id"])
    return redirect(url_for("admin.books"))


@admin_bp.get("/books/file/<path:relpath>")
def books_download(relpath):
    _require_role_html(CONTENT_ADMIN_ROLES)
    if current_app.config.get('CLOUD_STORAGE'):
        from io import BytesIO
        from .cloud_books import download_book
        from vercel.blob import BlobNotFoundError
        try:
            data, filename = download_book(relpath)
        except (KeyError, BlobNotFoundError):
            abort(404)
        return send_file(BytesIO(data), mimetype='application/pdf',
                         as_attachment=True, download_name=filename)
    base = Path(_base())
    target = (base / relpath).resolve()
    if base.resolve() not in target.parents or not target.is_file():
        abort(404)
    return send_file(str(target), as_attachment=True)


@admin_bp.get("/questions")
def questions():
    _require_role_html(CONTENT_ADMIN_ROLES)
    level = request.args.get("level", LEVEL_ORDER[0])
    subjects = subjects_of(level)
    subject = request.args.get("subject", subjects[0])
    bank = read_custom_questions(_base()).get(
        "%s|%s" % (level, subject), {"mcq": [], "short": [], "long": []})
    return render_template(
        "admin/questions.html", levels=LEVEL_ORDER, labels=LEVEL_LABELS,
        level=level, subjects=subjects, subject=subject, bank=bank)


@admin_bp.post("/questions/add")
def questions_add():
    _require_role_html(CONTENT_ADMIN_ROLES)
    level = request.form.get("level", "")
    subject = request.form.get("subject", "")
    kind = request.form.get("kind", "")
    try:
        if kind == "mcq":
            payload = {
                "question": request.form.get("question", ""),
                "options": [request.form.get("option%d" % n, "")
                            for n in range(1, 5)],
                "answer": request.form.get("answer", "")}
        else:
            payload = {"question": request.form.get("question", "")}
        add_question(level, subject, kind, payload, _base())
    except ValueError as exc:
        abort(400, str(exc))
    record_audit_event(
        action="admin.question_added", target_type="question_bank",
        target_id=f"{level}|{subject}", actor_user_id=g.user["id"],
        metadata={"kind": kind})
    return redirect(url_for("admin.questions", level=level, subject=subject))


@admin_bp.post("/questions/bulk")
def questions_bulk():
    _require_role_html(CONTENT_ADMIN_ROLES)
    level = request.form.get("level", "")
    subject = request.form.get("subject", "")
    kind = request.form.get("kind", "")
    try:
        count = add_questions_bulk(level, subject, kind,
                                   request.form.get("text", ""), _base())
    except ValueError as exc:
        abort(400, str(exc))
    record_audit_event(
        action="admin.questions_bulk_added", target_type="question_bank",
        target_id=f"{level}|{subject}", actor_user_id=g.user["id"],
        metadata={"kind": kind, "count": count})
    return redirect(url_for("admin.questions", level=level, subject=subject))


@admin_bp.post("/questions/delete")
def questions_delete():
    _require_role_html(CONTENT_ADMIN_ROLES)
    level = request.form.get("level", "")
    subject = request.form.get("subject", "")
    try:
        delete_question(level, subject, request.form.get("kind", ""),
                        int(request.form.get("index", -1)), _base())
    except (IndexError, ValueError):
        abort(404)
    record_audit_event(
        action="admin.question_deleted", target_type="question_bank",
        target_id=f"{level}|{subject}", actor_user_id=g.user["id"])
    return redirect(url_for("admin.questions", level=level, subject=subject))


# ------------------------------- Structured Reviewed Questions & Drive Sync (HTML)

@admin_bp.get("/coverage")
def coverage_page():
    import json
    from .edition_policy import current_approval

    _require_role_html(CONTENT_ADMIN_ROLES)
    books = db().execute("""SELECT * FROM library_books
        WHERE publication_status='published' AND sync_status='active'
        AND level IN ('9','10') ORDER BY level DESC,subject,medium""").fetchall()
    counts = db().execute("""SELECT b.id,q.chapter,q.kind,count(*) AS n
        FROM questions q JOIN library_books b ON b.id=q.source_book_id
        AND q.level=b.level AND q.subject=b.subject AND q.medium=b.medium
        AND q.textbook_edition=b.edition
        WHERE q.review_status='reviewed' AND q.scope='platform'
        AND trim(q.source_page_ref)<>'' AND b.level IN ('9','10')
        GROUP BY b.id,q.chapter,q.kind""").fetchall()
    index = {(x['id'],x['chapter'],x['kind']):x['n'] for x in counts}
    rows = []
    for book in books:
        if not current_approval(dict(book)):
            continue
        for chapter in json.loads(book['chapters_json']):
            values = [index.get((book['id'],chapter,k),0) for k in ('mcq','short','long')]
            gap = sum(max(0,n-v) for n,v in zip((15,15,8),values))
            rows.append(dict(book=book,chapter=chapter,counts=values,gap=gap))
    return render_template("admin/coverage.html", rows=sorted(rows,key=lambda x:-x["gap"]),
                           total=sum(x["gap"] for x in rows))


@admin_bp.get("/reviewed-questions")
def reviewed_questions_page():
    _require_role_html(CONTENT_ADMIN_ROLES)
    level = request.args.get("level", "")
    subject = request.args.get("subject", "")
    status = request.args.get("status", "")
    chapter = request.args.get("chapter", "")
    questions = list_structured_questions(level=level, subject=subject, review_status=status,
                                          chapter=chapter, limit=500)
    books = list_library_books(include_unpublished=True)
    return render_template(
        "admin/reviewed_questions.html",
        questions=questions,
        chapter_filter=chapter,
        books=books,
        levels=LEVEL_ORDER,
        labels=LEVEL_LABELS,
        level_filter=level,
        subject_filter=subject,
        status_filter=status,
        message=request.args.get("message"),
        error=request.args.get("error"),
    )


@admin_bp.post("/reviewed-questions/approve-selected")
def approve_selected():
    _require_role_html(CONTENT_ADMIN_ROLES)
    if request.form.get("confirm_review") != "1":
        abort(400, "Confirm that you have reviewed the selected questions.")
    raw = request.form.getlist("question_id")
    if any(not re.fullmatch(r"[1-9][0-9]{0,18}", item) for item in raw):
        abort(400, "Invalid question selection.")
    try:
        approve_selected_drafts([int(item) for item in raw], reviewer=g.user)
    except ValueError as exc:
        return redirect(url_for("admin.reviewed_questions_page", error=str(exc)))
    return redirect(url_for("admin.reviewed_questions_page", status="draft",
                            message=f"Approved {len(raw)} questions. Check the edition under Library review."))


@admin_bp.post("/reviewed-questions/add")
def reviewed_questions_add():
    _require_role_html(CONTENT_ADMIN_ROLES)
    kind = request.form.get("kind", "")
    payload = {
        "level": request.form.get("level", ""),
        "subject": request.form.get("subject", ""),
        "chapter": request.form.get("chapter", ""),
        "medium": request.form.get("medium", "English Medium"),
        "board": request.form.get("board", ""),
        "textbook_edition": request.form.get("textbook_edition", ""),
        "source_book_id": request.form.get("source_book_id", ""),
        "source_page_ref": request.form.get("source_page_ref", ""),
        "kind": kind,
        "prompt_text": request.form.get("prompt_text", ""),
        "default_marks": request.form.get("default_marks", "1"),
        "difficulty": request.form.get("difficulty", ""),
        "options": [request.form.get(f"option{i}", "") for i in range(1, 5)] if kind == "mcq" else [],
        "correct_answer": request.form.get("correct_answer", ""),
    }
    try:
        create_structured_question(payload, actor=g.user, scope="platform")
    except (ValueError, PermissionError) as exc:
        return redirect(url_for("admin.reviewed_questions_page", error=str(exc)))
    return redirect(url_for("admin.reviewed_questions_page", message="Question added in draft status for review."))


@admin_bp.post("/reviewed-questions/<int:qid>/review")
def reviewed_questions_review(qid):
    _require_role_html(CONTENT_ADMIN_ROLES)
    try:
        review_structured_question(
            qid, reviewer=g.user,
            decision=request.form.get("decision", ""),
            note=request.form.get("note", ""),
        )
    except KeyError:
        abort(404)
    except (ValueError, PermissionError) as exc:
        return redirect(url_for("admin.reviewed_questions_page", error=str(exc)))
    return redirect(url_for("admin.reviewed_questions_page", message="Question review status updated."))


@admin_bp.get("/drive")
def drive_page():
    _require_role_html(CONTENT_ADMIN_ROLES)
    return render_template(
        "admin/drive_library.html",
        folder_id=configured_drive_folder_id(),
        has_credentials=bool(current_app.config.get("GOOGLE_DRIVE_CREDENTIALS_JSON")),
        runs=list_sync_runs(limit=15),
        books=list_library_books(include_unpublished=True),
        message=request.args.get("message"),
        error=request.args.get("error"),
    )


@admin_bp.post("/drive/sync")
def drive_sync_trigger():
    _require_role_html(CONTENT_ADMIN_ROLES)
    try:
        run = start_sync_run(actor=g.user)
        result = run_sync_step(run["id"], actor=g.user, max_pages=3)
    except (ValueError, DriveSyncError) as exc:
        return redirect(url_for("admin.drive_page", error=str(exc)))
    msg = (
        f"Sync run #{result['id']} status: {result['status']} "
        f"(discovered {result['files_discovered']}, added {result['files_added']}, "
        f"updated {result['files_updated']}, missing {result['files_marked_missing']})."
    )
    if result.get("error_summary"):
        return redirect(url_for("admin.drive_page", error=f"{msg} Error: {result['error_summary']}"))
    return redirect(url_for("admin.drive_page", message=msg))


@admin_bp.post("/drive/books/<int:book_id>/review")
def drive_book_review_page(book_id):
    _require_role_html(CONTENT_ADMIN_ROLES)
    try:
        review_library_book(book_id, actor=g.user, updates=dict(request.form))
    except KeyError:
        abort(404)
    except (ValueError, PermissionError) as exc:
        return redirect(url_for("admin.drive_page", error=str(exc)))
    return redirect(url_for("admin.drive_page", message="Book metadata updated."))


# --------------------------------------------------------------- API

@admin_api_bp.get("/summary")
def api_summary():
    return jsonify(books_summary(_base()))


@admin_api_bp.get("/users")
def api_users():
    err = _require_role_api(USER_ADMIN_ROLES)
    if err:
        return err
    return jsonify({
        "users": _search_users(
            request.args.get("q", ""),
            request.args.get("role", ""),
            request.args.get("status", ""),
        )
    })


@admin_api_bp.post("/users/invite")
def api_users_invite():
    err = _require_role_api(USER_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        invited = _invite_platform_user(
            name=body.get("name", ""),
            email=body.get("email", ""),
            role=body.get("role", ROLE_USER),
            reason=body.get("reason", ""),
            actor=g.user,
        )
    except (ValueError, *INTEGRITY_ERRORS) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"user": invited}), 201


@admin_api_bp.post("/users/<int:target_user_id>/role")
def api_users_role(target_user_id):
    err = _require_role_api(USER_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        updated = _change_user_role(
            target_user_id=target_user_id,
            new_role=body.get("role", ""),
            reason=body.get("reason", ""),
            actor=g.user,
        )
    except KeyError:
        return jsonify({"error": "User not found."}), 404
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"user": updated})


@admin_api_bp.post("/users/<int:target_user_id>/status")
def api_users_status(target_user_id):
    err = _require_role_api(USER_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        updated = _change_user_status(
            target_user_id=target_user_id,
            new_status=body.get("status", ""),
            reason=body.get("reason", ""),
            actor=g.user,
        )
    except KeyError:
        return jsonify({"error": "User not found."}), 404
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"user": updated})


@admin_api_bp.get("/institutes")
def api_institutes_list():
    err = _require_role_api(USER_ADMIN_ROLES)
    if err:
        return err
    return jsonify({"institutes": _list_all_institutes()})


@admin_api_bp.post("/institutes")
def api_institutes_create():
    err = _require_role_api(USER_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    owner_id = body.get("owner_user_id")
    if not owner_id and body.get("owner_email"):
        owner = db().execute("SELECT id FROM users WHERE email=?",
                             (str(body["owner_email"]).strip().lower(),)).fetchone()
        owner_id = owner["id"] if owner else None
    if not owner_id:
        return jsonify({"error": "Valid owner_user_id or owner_email is required."}), 400
    try:
        seat_limit = int(body.get("seat_limit", 5))
        inst = create_institute(
            name=body.get("name", ""),
            owner_user_id=int(owner_id),
            seat_limit=seat_limit,
            actor_user_id=g.user["id"],
            reason=body.get("reason", ""),
        )
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"institute": inst}), 201


@admin_api_bp.get("/audit")
def api_audit_list():
    err = _require_role_api(USER_ADMIN_ROLES)
    if err:
        return err
    try:
        limit = max(1, min(int(request.args.get("limit", "100")), 500))
    except (TypeError, ValueError):
        return jsonify({"error": "limit must be a whole number."}), 400
    events = list_audit_events(
        limit=limit,
        action=request.args.get("action", ""),
        target_type=request.args.get("target_type", ""),
    )
    return jsonify({"events": events})


# ----------------------------------------- Billing & subscriptions (API)

@admin_api_bp.get("/billing/payments")
def api_billing_payments():
    err = _require_role_api(BILLING_ADMIN_ROLES)
    if err:
        return err
    return jsonify({"payments": list_admin_payments(request.args.get("status", ""))})


@admin_api_bp.post("/billing/settings")
def api_billing_settings():
    err = _require_role_api(USER_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        update_billing_settings(
            payment_instructions=body.get("payment_instructions", ""),
            support_contact=body.get("support_contact", ""),
            checkout_enabled=bool(body.get("checkout_enabled", False)),
            actor=g.user,
            reason=body.get("reason", ""),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"settings": get_billing_settings()})


@admin_api_bp.post("/billing/plans/<code_name>")
def api_billing_plan(code_name):
    err = _require_role_api(USER_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        update_plan_config(
            code=code_name,
            price_major=body.get("price_major"),
            currency=body.get("currency", "PKR"),
            billing_enabled=bool(body.get("billing_enabled", False)),
            default_seat_limit=body.get("default_seat_limit"),
            actor=g.user,
            reason=body.get("reason", ""),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"plans": get_plans()})


@admin_api_bp.post("/billing/payments/<int:submission_id>/approve")
def api_billing_approve(submission_id):
    err = _require_role_api(BILLING_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        res = approve_payment_submission(
            submission_id, reviewer=g.user, reason=body.get("reason", "")
        )
    except KeyError:
        return jsonify({"error": "Submission not found."}), 404
    except DuplicateApprovalError as exc:
        return jsonify({"error": str(exc)}), 409
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({
        "submission_id": res["submission_id"],
        "acknowledgement_no": res["acknowledgement_no"],
        "subscription_id": res["subscription"]["id"],
    })


@admin_api_bp.post("/billing/payments/<int:submission_id>/decision")
def api_billing_decision(submission_id):
    err = _require_role_api(BILLING_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        reject_or_clarify_payment(
            submission_id, reviewer=g.user,
            decision=body.get("decision", ""), reason=body.get("reason", ""),
        )
    except KeyError:
        return jsonify({"error": "Submission not found."}), 404
    except DuplicateApprovalError as exc:
        return jsonify({"error": str(exc)}), 409
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"status": body.get("decision")})


@admin_api_bp.post("/billing/subscriptions/complimentary")
def api_billing_complimentary():
    err = _require_role_api(USER_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        sub = grant_complimentary_membership(
            scope_type=body.get("scope_type", "user"),
            target_id=int(body.get("target_id", 0)),
            plan_code=body.get("plan_code", "premium_teacher"),
            actor=g.user,
            reason=body.get("reason", ""),
            duration_days=int(body.get("duration_days", 30)),
            seat_limit=body.get("seat_limit"),
        )
    except KeyError:
        return jsonify({"error": "Target user or institute not found."}), 404
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"subscription_id": sub["id"], "source": sub["source"]}), 201


@admin_api_bp.post("/billing/subscriptions/<int:sub_id>/revoke")
def api_billing_revoke(sub_id):
    err = _require_role_api(USER_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        res = revoke_subscription(sub_id, actor=g.user, reason=body.get("reason", ""))
    except KeyError:
        return jsonify({"error": "Subscription not found."}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(res)


@admin_api_bp.get("/books")
def api_books():
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    return jsonify({"books": list_books(_base())})


@admin_api_bp.post("/books")
def api_books_add():
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        book = add_book(body, base=_base())
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"book": book}), 201


@admin_api_bp.post("/books/upload")
def api_books_upload():
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    upload = request.files.get("pdf")
    if not upload or not upload.filename:
        return jsonify({"error": "A PDF file field 'pdf' is required."}), 400
    if not upload.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF book files are accepted."}), 400
    content = upload.read()
    if not content.startswith(b"%PDF-"):
        abort(400, "Invalid PDF file signature.")
    meta = {name: request.form.get(name, "") for name in
            ("title", "level", "subject", "author", "publisher",
             "edition", "year", "medium", "chapters")}
    if not meta["title"]:
        meta["title"] = Path(upload.filename).stem.replace(
            "-", " ").replace("_", " ").title()
    try:
        book = add_book(meta, file_bytes=content,
                        filename=upload.filename, base=_base())
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"book": book}), 201


@admin_api_bp.delete("/books/<book_id>")
def api_books_delete(book_id):
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    try:
        removed = delete_book(book_id, _base())
    except KeyError:
        return jsonify({"error": "No manual book %r." % book_id}), 404
    return jsonify({"removed": removed})


@admin_api_bp.post("/books/import")
def api_books_import():
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    if not current_app.config.get("ALLOW_LOCAL_IMPORT"):
        abort(403)
    body = request.get_json(silent=True) or {}
    try:
        result = import_books_from_folder(body.get("folder", ""), _base())
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@admin_api_bp.get("/questions")
def api_questions():
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    level = request.args.get("level", "")
    subject = request.args.get("subject", "")
    bank = read_custom_questions(_base()).get(
        "%s|%s" % (level, subject), {"mcq": [], "short": [], "long": []})
    return jsonify({"level": level, "subject": subject, "bank": bank})


@admin_api_bp.post("/questions")
def api_questions_add():
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        entry = add_question(str(body.get("level", "")),
                             str(body.get("subject", "")),
                             str(body.get("kind", "")), body, _base())
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"added": entry}), 201


@admin_api_bp.delete("/questions")
def api_questions_delete():
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        removed = delete_question(str(body.get("level", "")),
                                  str(body.get("subject", "")),
                                  str(body.get("kind", "")),
                                  int(body.get("index", -1)), _base())
    except (IndexError, TypeError, ValueError):
        return jsonify({"error": "No such manual question."}), 404
    return jsonify({"removed": removed})


# ------------------------------- Structured Reviewed Questions & Drive Sync (API)

@admin_api_bp.get("/reviewed-questions")
def api_reviewed_questions_list():
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    return jsonify({
        "questions": list_structured_questions(
            level=request.args.get("level", ""),
            subject=request.args.get("subject", ""),
            chapter=request.args.get("chapter", ""),
            medium=request.args.get("medium", ""),
            edition=request.args.get("edition", ""),
            review_status=request.args.get("status", ""),
        )
    })


@admin_api_bp.post("/reviewed-questions")
def api_reviewed_questions_add():
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        created = create_structured_question(body, actor=g.user, scope="platform")
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"question": created}), 201


@admin_api_bp.post("/reviewed-questions/<int:qid>/review")
def api_reviewed_questions_review(qid):
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        updated = review_structured_question(
            qid, reviewer=g.user,
            decision=str(body.get("decision") or ""),
            note=str(body.get("note") or ""),
        )
    except KeyError:
        return jsonify({"error": "Question not found."}), 404
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"question": updated})


@admin_api_bp.get("/drive/books")
def api_drive_books():
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    return jsonify({"books": list_library_books(include_unpublished=True), "runs": list_sync_runs()})


@admin_api_bp.post("/drive/books/<int:book_id>/review")
def api_drive_book_review(book_id):
    err = _require_role_api(CONTENT_ADMIN_ROLES)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        updated = review_library_book(book_id, actor=g.user, updates=body)
    except KeyError:
        return jsonify({"error": "Book not found."}), 404
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"book": updated})

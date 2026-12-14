"""Server-side platform roles, institute roles, and safety guards."""

from functools import wraps
from flask import abort, g, jsonify, request

ROLE_USER = "user"
ROLE_CONTENT_REVIEWER = "content_reviewer"
ROLE_BILLING_REVIEWER = "billing_reviewer"
ROLE_PLATFORM_ADMIN = "platform_admin"
ROLE_SUPER_ADMIN = "super_admin"

PLATFORM_ROLES = (
    ROLE_USER,
    ROLE_CONTENT_REVIEWER,
    ROLE_BILLING_REVIEWER,
    ROLE_PLATFORM_ADMIN,
    ROLE_SUPER_ADMIN,
)

ADMIN_PANEL_ROLES = frozenset({
    ROLE_CONTENT_REVIEWER,
    ROLE_BILLING_REVIEWER,
    ROLE_PLATFORM_ADMIN,
    ROLE_SUPER_ADMIN,
})

USER_ADMIN_ROLES = frozenset({ROLE_PLATFORM_ADMIN, ROLE_SUPER_ADMIN})
CONTENT_ADMIN_ROLES = frozenset({ROLE_CONTENT_REVIEWER, ROLE_PLATFORM_ADMIN, ROLE_SUPER_ADMIN})
BILLING_ADMIN_ROLES = frozenset({ROLE_BILLING_REVIEWER, ROLE_PLATFORM_ADMIN, ROLE_SUPER_ADMIN})

ROLE_LABELS = {
    ROLE_USER: "Teacher / User",
    ROLE_CONTENT_REVIEWER: "Content Reviewer",
    ROLE_BILLING_REVIEWER: "Billing Reviewer",
    ROLE_PLATFORM_ADMIN: "Platform Admin",
    ROLE_SUPER_ADMIN: "Super Admin",
}

INSTITUTE_ROLE_OWNER = "owner"
INSTITUTE_ROLE_COORDINATOR = "coordinator"
INSTITUTE_ROLE_TEACHER = "teacher"

INSTITUTE_ROLES = (
    INSTITUTE_ROLE_OWNER,
    INSTITUTE_ROLE_COORDINATOR,
    INSTITUTE_ROLE_TEACHER,
)

INSTITUTE_ROLE_LABELS = {
    INSTITUTE_ROLE_OWNER: "Institute Owner",
    INSTITUTE_ROLE_COORDINATOR: "Coordinator",
    INSTITUTE_ROLE_TEACHER: "Teacher",
}


def user_role(user) -> str:
    if not user:
        return ROLE_USER
    return user["platform_role"] if "platform_role" in user.keys() else ROLE_USER


def has_platform_role(user, roles) -> bool:
    if not user:
        return False
    if isinstance(roles, str):
        return user_role(user) == roles
    return user_role(user) in roles


def is_platform_admin(user) -> bool:
    return has_platform_role(user, ADMIN_PANEL_ROLES)


def assignable_roles_for(actor) -> tuple[str, ...]:
    """Return platform roles that ``actor`` is authorized to grant."""
    role = user_role(actor)
    if role == ROLE_SUPER_ADMIN:
        return PLATFORM_ROLES
    if role == ROLE_PLATFORM_ADMIN:
        return (ROLE_USER, ROLE_CONTENT_REVIEWER, ROLE_BILLING_REVIEWER)
    return ()


def can_modify_target_user(actor, target_role: str, new_role: str | None = None) -> bool:
    """Enforce privilege hierarchy so platform_admin cannot touch super_admin or escalate."""
    actor_role = user_role(actor)
    if actor_role == ROLE_SUPER_ADMIN:
        return new_role is None or new_role in PLATFORM_ROLES
    if actor_role == ROLE_PLATFORM_ADMIN:
        if target_role in USER_ADMIN_ROLES:
            return False
        if new_role is not None and new_role not in assignable_roles_for(actor):
            return False
        return True
    return False


def require_platform_roles(*allowed_roles):
    """Route decorator enforcing server-side platform role checks."""
    allowed = frozenset(allowed_roles)

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not getattr(g, "user", None):
                if request.path.startswith("/api/"):
                    return jsonify(error="Sign in required."), 401
                abort(401)
            if not has_platform_role(g.user, allowed):
                if request.path.startswith("/api/"):
                    return jsonify(error="Insufficient permissions."), 403
                abort(403, "You do not have permission to access this area.")
            return view(*args, **kwargs)
        return wrapped
    return decorator


def ensure_remaining_active_admin(connection, *, excluding_user_id: int, target_current_role: str):
    """Prevent suspending, removing, or demoting the final active platform/super admin."""
    if target_current_role not in USER_ADMIN_ROLES:
        return
    connection.lock("platform-admins")
    if target_current_role == ROLE_SUPER_ADMIN:
        remaining_supers = connection.execute(
            "SELECT count(*) AS total FROM users "
            "WHERE platform_role='super_admin' AND status='active' AND id<>?",
            (excluding_user_id,),
        ).fetchone()["total"]
        if remaining_supers < 1:
            raise ValueError("Cannot remove or disable the final active super administrator.")
    remaining_admins = connection.execute(
        "SELECT count(*) AS total FROM users "
        "WHERE platform_role IN ('super_admin', 'platform_admin') AND status='active' AND id<>?",
        (excluding_user_id,),
    ).fetchone()["total"]
    if remaining_admins < 1:
        raise ValueError("Cannot remove or disable the final active platform administrator.")

"""Safely bootstrap an initial platform super_admin account.

Usage:
    python scripts/bootstrap_admin.py --email admin@school.edu.pk

Behavior:
- Promotes an existing active account to ``super_admin`` ONLY when zero active
  ``super_admin`` accounts exist (unless ``--allow-additional`` is explicitly passed).
- Never embeds or emails a plaintext password.
- Records an immutable audit event.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from punjab_test_studio.web import create_app  # noqa: E402
from punjab_test_studio.web.audit import record_audit_event  # noqa: E402
from punjab_test_studio.web.database import db  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Bootstrap initial super_admin role.")
    parser.add_argument("--email", required=True, help="Existing user email to promote.")
    parser.add_argument("--allow-additional", action="store_true",
                        help="Allow promoting even if an active super_admin already exists.")
    args = parser.parse_args()
    email = args.email.strip().lower()

    app = create_app()
    with app.app_context():
        with db().transaction():
            db().lock("platform-admins")
            active_supers = db().execute(
                "SELECT count(*) AS total FROM users WHERE platform_role='super_admin' AND status='active'"
            ).fetchone()["total"]
            if active_supers > 0 and not args.allow_additional:
                raise SystemExit(
                    "Refusing to bootstrap: an active super_admin already exists. "
                    "Use the Admin Panel or pass --allow-additional explicitly."
                )
            user = db().execute("SELECT id, email, status, platform_role FROM users WHERE email=?", (email,)).fetchone()
            if user is None:
                raise SystemExit(f"No user found with email {email!r}. Sign up first, then run bootstrap.")
            if user["status"] != "active":
                raise SystemExit(f"User {email!r} is not active (status={user['status']}).")
            db().execute("UPDATE users SET platform_role='super_admin' WHERE id=?", (user["id"],))
            record_audit_event(
                action="admin.bootstrap_super_admin",
                target_type="user",
                target_id=user["id"],
                actor_user_id=user["id"],
                reason="CLI initial super_admin bootstrap",
                metadata={"previous_role": user["platform_role"], "new_role": "super_admin"},
                connection=db(),
            )
        print(f"Promoted {email} to super_admin.")


if __name__ == "__main__":
    main()

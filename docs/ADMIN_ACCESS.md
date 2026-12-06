# Admin workspace (v3 — Named Roles)

Administration is controlled by named accounts and server-side roles stored in
the database (`users.platform_role`). Shared-password admin elevation
(`PTS_ADMIN_PASSWORD`) has been retired.

## Platform roles

| Role | Capabilities |
| --- | --- |
| `super_admin` | Full administration, assigning/revoking `platform_admin` and `super_admin`, users, institutes, content, and audit log. |
| `platform_admin` | User search, invites, suspend/reactivate, assigning `user` / `content_reviewer` / `billing_reviewer`, institutes, content, and audit log. |
| `content_reviewer` | Manage question library and reference books. |
| `billing_reviewer` | Reserved for Phase 3 manual payment review. |
| `user` | Standard teacher account (no admin panel access). |

## Safe initial bootstrap

1. **Via environment (first signup only):** set `PTS_BOOTSTRAP_ADMIN_EMAIL` to
   the owner's email address before signing up. That account is promoted to
   `super_admin` **only** when zero active `super_admin` accounts exist.
2. **Via CLI (existing account):**
   ```powershell
   python scripts/bootstrap_admin.py --email admin@school.edu.pk
   ```

The platform enforces a server-side safeguard preventing the final active
`super_admin` or platform administrator from being demoted or suspended.

## Invitations and audit trail

- Admin and institute invitations issue cryptographically random single-use
  setup links (`auth_tokens`, stored as SHA-256 hashes, valid for 72 hours).
  Plaintext passwords are never generated or emailed.
- Every role change, suspension, reactivation, institute change, and bootstrap
  action is recorded in `audit_events` with actor, target, reason, and UTC
  timestamp (displayed in `Asia/Karachi`).

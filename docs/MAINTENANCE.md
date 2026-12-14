# Maintenance, Migration, and Release Runbook (ITONIX Test Studio v3)

## Storage, environments, and strict isolation

- **Local development:** SQLite (`PTS_DATA_DIR/studio.sqlite3`), local `.session-key`, local `private_receipts/`, local `private_logos/`, and optional explicit `PTS_MAIL_PROVIDER=dev_outbox` (which is hard-blocked in production and on Vercel).
- **Preview / Staging (Vercel):** Dedicated preview Neon PostgreSQL (`DATABASE_URL`), dedicated private Vercel Blob store (`BLOB_READ_WRITE_TOKEN`), dedicated preview `SECRET_KEY`, and sandbox/non-production SMTP credentials. **Never point preview or `PTS_TEST_DATABASE_URL` at production.**
- **Production (Vercel `sin1`):** Dedicated production Neon PostgreSQL, dedicated private Vercel Blob store (reference PDFs, private payment receipts, sanitized custom logos), dedicated `SECRET_KEY` (>=32 chars), canonical `PTS_APP_BASE_URL=https://edu.itonixsolutions.com`, real SMTP credentials, and read-only Google Drive Service Account credentials (`drive.readonly`) shared with folder `19dv241mY6lhMMCa6ARYEPdFe7C-SvgCv`.
- The app refuses to start on Vercel without a durable `DATABASE_URL`, stable `SECRET_KEY`, and rejects `dev_outbox` email mode or untrusted `Host` header auth-link construction.

## Automated checks and quality gates

Every push to `main` or `feature/**` and every pull request runs `.github/workflows/ci.yml`:
1. **Backend, Auth, RBAC, Billing, Snapshot, Reviewed Bank, Patterns, Branding, Urdu PDF, and Release-Hardening tests** on Python 3.12 and 3.13.
2. **Real PostgreSQL 17 integration & concurrency tests** (`tests/test_postgres.py`): persistence, ownership, session revocation, concurrent quota boundary reservation, duplicate payment approval race, concurrent draft optimistic locking, and transaction rollback.
3. **Question-bank structural check:** `python scripts/check_bank.py` (all 68 level/subject combinations).
4. **Dependency vulnerability audit:** `python -m pip_audit -r requirements.txt --strict`.
5. **Static security analysis:** `python -m bandit -r src -ll` (blocks Medium and High findings; Low findings remain visible for review).
6. **Lint / bug check:** `python -m ruff check --select E9,F,B src tests` (recommended locally before opening PRs).

Weekly scheduled runs re-audit pinned dependencies against new advisories; Dependabot proposes weekly Python and GitHub Actions updates.

## Schema migrations (v1 → v7 additive roadmap)

`scripts/migrate.py` applies all additive schema migrations up to `CURRENT_SCHEMA_VERSION = 7` idempotently under a PostgreSQL advisory lock (`pg_advisory_lock`):
- **v1:** `users`, `sessions`, `papers`, `rate_limits`, `books`, `custom_questions`
- **v2:** named platform roles & account lifecycle on `users`, `active_institute_id` on `sessions`, `institute_id` on `papers`, `auth_tokens`, `institutes`, `institute_members`, `audit_events` (backfills pre-v2 users with `created_at` and `free_cycle_anchor_at`)
- **v3:** `plans`, `billing_settings`, `subscriptions`, `payment_submissions`, `payment_events`, `generation_requests` (paid plans start with `billing_enabled=0` and `price_minor=NULL` until configured by admin)
- **v4:** `paper_documents`, `paper_revisions` (immutable paper snapshots; legacy `papers` remain fully readable)
- **v5:** `library_books`, `drive_sync_runs`, `questions` (structured reviewed question bank & resumable Drive metadata sync)
- **v6:** `paper_patterns`, `paper_sets`, additive `paper_set_id` & `version_label` on `paper_documents`
- **v7:** `branding_profiles`, additive `show_marking_table` & `branding_snapshot_json` on `paper_documents`

Cloud application startup never runs DDL implicitly or falls back to SQLite.

### Preview migration rehearsal (mandatory before production release)

After linking the intended Vercel project, pull **preview/development** values into ignored `.env.local` (never print or commit it):

```powershell
vercel env pull .env.local --yes
python -m pip install -r requirements-dev.txt python-dotenv
python -m dotenv -f .env.local run -- python scripts/migrate.py
python -m dotenv -f .env.local run -- python scripts/check_cloud.py
```

Bootstrap the initial platform `super_admin` once on a fresh or pre-v2 database (only succeeds when zero active `super_admin` accounts exist):

```powershell
python -m dotenv -f .env.local run -- python scripts/bootstrap_admin.py --email admin@example.com
```

Verify the preview deployment end-to-end before merging:
- Existing account sign-in, email verification & password reset links (using real sandbox SMTP), and legacy saved-paper opening.
- Free quota counter, 15/30-day cycle enforcement, zero-credit edit/reopen/download, and manual billing review queue (receipt upload/download isolation, duplicate-approval 409).
- Paper editor (`409` conflict guard, finalized lock), Pattern Builder (`Attempt any N of M`), and A/B/C multi-version synchronized keys.
- Custom Premium/Institute branding, sanitized PNG logo, Urdu Nastaliq PDF visual inspection, and optional blank marking table (confirming all 8 numeric cells are strictly empty).
- Admin Google Drive read-only sync against the textbook folder.

### Production migration and rollout

1. **Back up production first** (see *Backup and recovery* below).
2. Pull production environment values into ignored `.env.production` and run **only** the additive migration:
   ```powershell
   python -m dotenv -f .env.production run -- python scripts/migrate.py
   ```
3. Promote the reviewed release via Vercel's Git integration once GitHub Actions `Quality gate` passes.
4. Configure real plan prices and payment instructions in `/admin/billing` **before** enabling paid checkout.
5. Verify sign-in, saved papers, paper generation, and English + Urdu PDF downloads in production.

## Backup and recovery

- **Local installation:** Pause writes and back up `PTS_DATA_DIR` (`studio.sqlite3`, `.session-key`, `books/`, `private_receipts/`, `private_logos/`).
- **Production (Neon PostgreSQL):** Export logical backups with `pg_dump --format=custom` before every schema migration and on a scheduled cadence, stored in an isolated backup location. Verify restore drills periodically in a non-production database.
- **Private Blob files:** Periodically back up reference PDFs, private payment receipts, and custom logos from the production Blob store to a separate private archive.

## Rollback procedure

> **Important:** Rolling back application code in Vercel **does not** roll back additive database schema changes (`schema_version = 7`). Because all v2–v7 schema changes are strictly additive and preserve v1 columns/tables (`users`, `sessions`, `papers`, `books`, `custom_questions`), rolling back to the previous application deployment remains safe without dropping tables.

1. In Vercel, promote the last known-good deployment to production immediately.
2. Verify sign-in, existing saved papers, paper generation, and PDF export.
3. For local git version comparison or phase-level rollback, use the tagged phase checkpoints (`v3.0.0-phase3` through `v3.0.0-phase8-rc1`).
4. Never run destructive `DROP TABLE` / `DROP COLUMN` statements during an incident; investigate in preview and roll forward with a tested fix.

## Security and operational hygiene

- **Secrets & logs:** Never commit `.env*` files, SMTP passwords, Service Account JSON, or `BLOB_READ_WRITE_TOKEN`. Audit logs automatically scrub sensitive keys; never log raw tokens, receipts, or credentials.
- **Admin access:** Shared `PTS_ADMIN_PASSWORD` elevation is permanently retired. Use named accounts with least-privilege roles (`super_admin`, `platform_admin`, `billing_reviewer`, `content_reviewer`); the system blocks demoting or suspending the final active platform administrator.
- **Upload limits:** Cloud multipart requests on Vercel must stay under 4 MB (receipts capped at 3.5 MB; custom logos capped at 2 MB PNG/JPEG/WebP re-encoded via Pillow; SVG and remote URLs rejected).
- **Content governance:** Uploaded or Drive-synced textbook PDFs are catalogued as `draft` references only; question extraction is not automatic, and structured questions require explicit reviewer sign-off (`reviewed`) before appearing in `reviewed_only` papers.

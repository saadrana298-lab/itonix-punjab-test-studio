# ITONIX Test Studio v3 — Phase 1 Baseline Audit & Architecture Design

> **Status:** Phase 1 Complete (Baseline & Design only; no application code or production changes applied)  
> **Baseline Commit:** `8d39a66` (`main`) · **Working Branch:** `feature/v3-platform-upgrade`  
> **Reference Production Site:** https://edu.itonixsolutions.com  
> **Reference Textbook Library:** https://drive.google.com/drive/folders/19dv241mY6lhMMCa6ARYEPdFe7C-SvgCv

---

## 1. Verified Existing System Baseline

Every claim about the existing codebase was verified directly against this checkout:

| Area | Verified State in Current Checkout | Evidence |
| --- | --- | --- |
| **Stack & Entry Points** | Python + Flask (`3.1.3`), Waitress (`3.0.2`) locally, Vercel Flask WSGI (`app.py` -> `wsgi.py` -> `create_app("production")`), Docker + Gunicorn option. | `app.py`, `wsgi.py`, `run.py`, `vercel.json`, `Dockerfile` |
| **Database** | Dual-driver `Database` wrapper (`src/punjab_test_studio/web/database.py`) supporting local SQLite (`studio.sqlite3`) and Neon PostgreSQL (`psycopg[binary]==3.3.9`) via `DATABASE_URL`. Schema is at `schema_version = 1` with 6 data tables (`users`, `papers`, `attempts`, `sessions`, `custom_books`, `custom_questions`). | `web/database.py`, `scripts/migrate.py` |
| **File Storage** | Private Vercel Blob (`vercel-blob==0.6.2`) when `PTS_CLOUD_STORAGE=1`, local `books/` folder otherwise. Upload size capped at 4 MB on Vercel (`MAX_CONTENT_LENGTH`), 20 MB locally. | `web/cloud_books.py`, `config.py` |
| **Deployment Pipeline** | GitHub Actions (`ci.yml`) runs `pytest` on Python 3.12 & 3.13 with Postgres 17 service, `scripts/check_bank.py`, `pip_audit --strict`, `bandit -r src -ll`, and a `Quality gate` job required by Vercel before production aliasing. | `.github/workflows/ci.yml`, `vercel.json`, `docs/MAINTENANCE.md` |
| **Identity & Sessions** | Email + scrypt password hashing, server-backed revocable `sessions` table (8h expiry, HttpOnly, SameSite=Lax, optional Secure via `PTS_HTTPS=1`), CSRF token validation, per-IP auth rate limiting (`attempts`, 20/15m). **No email verification, no password reset, no user roles, no `created_at` column.** | `web/auth.py`, `web/database.py` |
| **Administration** | Shared-password elevation (`PTS_ADMIN_PASSWORD`) on top of any signed-in teacher account (`session["pts_admin"] = True`). Disabled by default when env var is absent. Manages only reference books and flat custom questions. | `web/admin.py`, `docs/ADMIN_ACCESS.md` |
| **Paper Generation & Links** | `core/engine.py` + `core/generators.py`. Web `/generate` creates a signed `itsdangerous` token containing `{p: params, s: seed}` (valid 7 days) + 200-entry in-memory cache `_PAPERS`. Rebuilds paper from `params + seed` on cache miss. Saving copies the JSON dict into `papers(owner, body)`. | `web/routes.py`, `web/api.py`, `core/engine.py` |
| **Question Banks** | `syllabus.json` has 9 levels and 68 level+subject pairs. `level_bank.json` has 43 keys (1,012 MCQs, 1,009 short, 323 long); `question_bank.json` has 9 shared keys; `books_catalog.json` has 124 entries. **Questions are NOT chapter-tagged, medium-tagged, edition-tagged, or review-workflow-tracked.** `fill_pool()` silently injects procedural/generic template questions ("Explain the main ideas of ...") whenever a bank runs short. | `core/generators.py`, `core/engine.py`, `data/*.json` |
| **PDF Export & Urdu** | ReportLab (`5.1.3`) A4 PDF with embedded `NotoSans-Regular.ttf` / `NotoSans-Bold.ttf` (SIL OFL 1.1) and 5.5% opacity ITONIX logo watermark. Hardcoded English-only `<select name="medium">` in `index.html`, hardcoded ITONIX branding in header/footer/watermark, no RTL shaping or Nastaliq font, no blank marking table. | `web/pdf_export.py`, `templates/index.html`, `templates/paper.html` |
| **Brand Identity** | Deep green (`#102F2D`), warm gold (`#E8B85C`), soft mint (`#EDF2F0`), outlined SVG/PNG wordmarks (`test-studio-logo.*`), zero external runtime CDN dependencies, strict CSP (`default-src 'self'`). | `web/static/css/brand.css`, `docs/BRANDING.md` |

---

## 2. Verified Gaps & Risks Against Upgrade Requirements

| Domain | Confirmed Gap in v2.5.0 | Risk if Shipped to Paid Users |
| --- | --- | --- |
| **Plans & Quotas** | No plans, no subscriptions, no usage tracking, no generation limits, no idempotency protection. Both `/generate` and `/api/v1/papers` generate without accounting. | Cannot enforce Free 15/30-day limits, prevent double-charges, or gate Premium/Institute capabilities. |
| **Manual Billing** | Zero billing models, payment instructions, receipt upload/storage, review queue, or audit history. | Cannot accept or verify manual payments safely. |
| **Identity & Admin** | Shared `PTS_ADMIN_PASSWORD` grants identical admin power to any signed-in user who knows it; no named admin roles, no suspension/reactivation, no email verification, no password reset, no audit log. | Non-repudiation failure, impossible per-admin revocation, no account recovery. |
| **Institutes / Multi-Tenancy** | Single-user `owner` column only; no institutes, seats, workspace isolation, or institute roles. | Cannot support Institute plans or prevent cross-tenant leaks. |
| **Paper Snapshots & Editing** | Unsaved paper URLs re-run `generate_paper(params, seed)` on cache miss; bank updates silently mutate papers. Saved papers are immutable JSON blobs with positional index URLs (`/saved/<index>/open`), no editing, no revisions, no optimistic locking. | Paid users lose reproducibility when banks change; positional index URLs race on concurrent deletes; no post-generation editing. |
| **Question Quality & Provenance** | `level_bank.json` and `custom_questions` lack chapter, medium, edition, book/page provenance, and review status. `fill_pool()` silently fills shortages with generic boilerplate. | Teachers selecting Chapter 3 get questions from other chapters or generic filler; unacceptable for verified textbook-based exams. |
| **Paper Patterns & A/B/C Versions** | Fixed 3 sections ("Attempt all"), no "Attempt any N out of M", no chapter weightings, no saved pattern templates, no multi-version A/B/C generation or per-version answer keys. | Cannot match real Punjab board / Cambridge paper structures or prevent classroom cheating with versions. |
| **Custom Branding** | School name is plain text only; logo, watermark, header, and footer are hardcoded to ITONIX assets. | Premium/Institute users cannot brand papers with their own institute identity. |
| **Urdu Nastaliq & Marking Table** | `index.html` hides Urdu medium; ReportLab + NotoSans cannot shape Arabic/Urdu Nastaliq ligatures or RTL bidi layout; no optional blank marking table in preview or PDF. | Urdu and bilingual papers render disconnected/backwards glyphs; marking table requirement missing. |
| **Google Drive Library Sync** | Static 124-entry `books_catalog.json` + local-folder copy script only. No Google Drive API integration, no recursive paginated sync, no change/missing detection, no private Drive proxy download. | Cannot synchronize or serve the ~202-PDF Drive library without bloating Git/Blob. |
| **Minor Repo Hygiene** | `.gitignore` line 33 (`.env*`) appears after `!.env.example` (line 10). Existing `users` table lacks `created_at`. | New untracked `.env.example` edits could be masked; existing users need an explicit cycle-anchor migration rule. |

---

## 3. Proposed Relational Schema & Migration Strategy

### 3.1 Migration Principles (PostgreSQL & SQLite Parity)
1. **Versioned Additive Migrations (`schema_version`):** Extend `web/database.py` and `scripts/migrate.py` with ordered, idempotent migration functions (`v1` -> `v2` -> ... -> `v7`). Each migration acquires `pg_advisory_xact_lock('itonix-schema-vN')` on PostgreSQL and runs inside a transaction (`BEGIN IMMEDIATE` on SQLite).
2. **Backward Compatibility:** Never drop or rename existing v1 tables/columns (`users`, `papers`, `sessions`, `attempts`, `custom_books`, `custom_questions`) during rollout so an application rollback never breaks the schema. Existing `papers` rows remain readable alongside new `paper_documents`.
3. **UTC Timestamps Everywhere:**
   - PostgreSQL: `TIMESTAMPTZ` (stored in UTC).
   - SQLite: ISO-8601 UTC text (`YYYY-MM-DDTHH:MM:SS.ffffff+00:00`) via a shared `web/time_utils.py` module so comparisons, parsing, and arithmetic behave identically across both databases.
   - Default UI display timezone: `Asia/Karachi` (`zoneinfo.ZoneInfo("Asia/Karachi")`, UTC+5).
4. **Parameterized SQL Only:** Keep `Database.execute()` parameterized (`?` -> `%s` on Postgres), never interpolating untrusted values.
5. **No Silent SQLite Divergence:** All locking, uniqueness constraints, foreign keys (`PRAGMA foreign_keys = ON` in SQLite), and atomic quota/approval tests run against both SQLite and PostgreSQL 17 in CI.

### 3.2 Schema Roadmap by Phase

#### Phase 2 — Identity, Roles, Institutes, Security & Audit (`schema_version = 2`)
- **Extend `users`** (additive `ALTER TABLE ... ADD COLUMN` if absent):
  - `created_at` (UTC timestamp; backfilled to migration UTC timestamp for pre-v2 accounts)
  - `free_cycle_anchor_at` (UTC timestamp; immutable registration anchor for Free 30-day cycles; backfilled to `created_at`)
  - `email_verified_at` (UTC timestamp, nullable; existing v1 accounts optionally marked legacy-grandfathered or prompted per policy — see Section 6)
  - `status` (`TEXT NOT NULL DEFAULT 'active'`: `'active' | 'suspended' | 'invited'`)
  - `platform_role` (`TEXT NOT NULL DEFAULT 'user'`: `'user' | 'content_reviewer' | 'billing_reviewer' | 'platform_admin' | 'super_admin'`)
  - `password_changed_at` (UTC timestamp, nullable)
  - `timezone` (`TEXT NOT NULL DEFAULT 'Asia/Karachi'`)
- **Extend `sessions`**:
  - `created_at`, `revoked_at`, `last_seen_at`, `active_institute_id` (nullable FK -> `institutes.id`), `session_flags_json`
- **New `auth_tokens`**:
  - `id`, `token_hash` (UNIQUE SHA-256 hex), `user_id` (FK -> `users.id`), `purpose` (`'email_verify' | 'password_reset' | 'admin_invite' | 'institute_invite'`), `payload_json`, `expires_at`, `used_at`, `created_at`, `created_by_user_id`
  - Indexes on `(user_id, purpose)`, `(expires_at)`.
- **New `institutes`**:
  - `id`, `name`, `slug` (UNIQUE), `owner_user_id` (FK -> `users.id`), `status` (`'active' | 'suspended'`), `seat_limit` (`INTEGER NOT NULL DEFAULT 5`), `created_at`, `updated_at`
- **New `institute_members`**:
  - `id`, `institute_id` (FK -> `institutes.id`), `user_id` (FK -> `users.id`), `role` (`'owner' | 'coordinator' | 'teacher'`), `status` (`'active' | 'invited' | 'removed'`), `invited_by_user_id`, `joined_at`, `updated_at`
  - `UNIQUE(institute_id, user_id)`
- **New `audit_events`**:
  - `id`, `created_at`, `actor_user_id` (nullable FK), `target_type`, `target_id`, `institute_id` (nullable), `action`, `reason`, `metadata_json` (scrubbed of secrets/tokens/receipt bytes), `ip_address`
  - Indexes on `(created_at)`, `(target_type, target_id)`, `(institute_id, created_at)`.

#### Phase 3 — Plans, Subscriptions, Quotas & Manual Billing (`schema_version = 3`)
- **New `plans`**:
  - `code` (`PRIMARY KEY`: `'free' | 'premium_teacher' | 'institute'`), `name`, `is_active`, `billing_enabled` (`BOOLEAN NOT NULL DEFAULT FALSE` until real price & payment instructions configured), `price_minor` (integer minor units, nullable until configured), `currency` (`TEXT NOT NULL DEFAULT 'PKR'`), `duration_days` (`INTEGER NOT NULL DEFAULT 30`), `default_seat_limit` (nullable), `features_json`, `updated_at`, `updated_by_user_id`
- **New `billing_settings`**:
  - `id` (`PRIMARY KEY DEFAULT 1`), `payment_instructions_md`, `support_contact`, `checkout_enabled` (`BOOLEAN NOT NULL DEFAULT FALSE`), `updated_at`, `updated_by_user_id`
- **New `subscriptions`**:
  - `id`, `scope_type` (`'user' | 'institute'`), `user_id` (nullable FK), `institute_id` (nullable FK), `plan_code` (FK -> `plans.code`), `status` (`'active' | 'expired' | 'revoked'`), `starts_at`, `expires_at`, `seat_limit` (for institutes), `source` (`'manual_payment' | 'complimentary' | 'admin_adjustment'`), `payment_submission_id` (nullable FK), `revoked_at`, `revoked_by_user_id`, `revoke_reason`, `created_at`, `updated_at`
  - Check constraint: exactly one of `user_id` or `institute_id` is non-null matching `scope_type`.
  - Indexes on `(user_id, status, expires_at)`, `(institute_id, status, expires_at)`.
- **New `payment_submissions`**:
  - `id`, `user_id` (FK), `institute_id` (nullable FK), `plan_code` (FK), `requested_seat_limit` (nullable), `snapshot_price_minor` (NOT NULL), `snapshot_currency` (NOT NULL), `snapshot_plan_name` (NOT NULL), `transaction_reference` (NOT NULL), `normalized_reference` (NOT NULL, indexed; partial unique index on non-rejected submissions to prevent accidental reference reuse), `paid_amount_minor` (NOT NULL), `payment_date` (DATE/TEXT), `receipt_storage_key` (private Blob/local key), `receipt_filename`, `receipt_mime`, `receipt_size_bytes`, `receipt_sha256`, `status` (`'pending_review' | 'approved' | 'rejected' | 'needs_clarification'`), `reviewer_user_id`, `reviewed_at`, `decision_reason`, `approved_subscription_id` (UNIQUE nullable FK — guarantees approval activates/renews at most once), `created_at`, `updated_at`
- **New `payment_events`**:
  - `id`, `payment_submission_id` (FK), `actor_user_id`, `event_type` (`'submitted' | 'clarification_requested' | 'resubmitted' | 'approved' | 'rejected'`), `note`, `created_at`
- **New `generation_requests`** (atomic quota & idempotency ledger):
  - `id`, `user_id` (FK), `institute_id` (nullable FK), `idempotency_key` (NOT NULL), `cycle_start_at` (nullable UTC timestamp for Free plan), `cycle_end_at` (nullable UTC timestamp), `requested_credits` (`INTEGER NOT NULL`, e.g., 1 for single paper, N for N versions), `consumed_credits` (`INTEGER NOT NULL DEFAULT 0`), `billing_mode` (`'free_quota' | 'premium_teacher' | 'institute'`), `status` (`'reserved' | 'committed' | 'released'`), `result_paper_set_id` (nullable), `error_code` (nullable), `created_at`, `finalized_at`
  - `UNIQUE(user_id, idempotency_key)`
  - Index on `(user_id, billing_mode, cycle_start_at, status)`.
- **New `rate_limit_events`** (or extend `attempts` with `bucket` column):
  - Covers per-user question-replacement rate limits, password-reset/verification throttling, and API generation rate limits.

#### Phase 4 — Immutable Paper Snapshots, Drafts & Editing (`schema_version = 4`)
- **New `paper_documents`**:
  - `id` (UUID/BIGSERIAL), `public_id` (URL-safe random ID), `owner_user_id` (FK), `institute_id` (nullable FK), `paper_set_id` (nullable FK, Phase 6), `version_label` (nullable: `'A' | 'B' | 'C'`), `status` (`'draft' | 'finalized'`), `current_revision` (`INTEGER NOT NULL DEFAULT 1`), `title`, `level`, `subject`, `board`, `medium`, `total_marks`, `show_marking_table` (`BOOLEAN NOT NULL DEFAULT FALSE`), `branding_snapshot_json` (nullable, locked on finalize), `legacy_paper_id` (nullable FK -> `papers.id` for seamless migration), `created_at`, `updated_at`, `finalized_at`
- **New `paper_revisions`**:
  - `id`, `paper_document_id` (FK), `revision_no` (`INTEGER NOT NULL`), `snapshot_json` (complete self-contained paper content: sections, questions with `source_question_id`, `provenance`, `is_modified`, `marks`, `options`, `answer`, instructions, calculated totals), `edited_by_user_id`, `change_summary`, `created_at`
  - `UNIQUE(paper_document_id, revision_no)`
  - **Optimistic concurrency:** Updates require `WHERE id = ? AND current_revision = ?`; conflict returns HTTP `409 Conflict`.

#### Phase 5 — Verified Question Bank & Google Drive Library (`schema_version = 5`)
- **New `library_books`**:
  - `id`, `source_type` (`'catalog' | 'manual' | 'google_drive'`), `drive_file_id` (UNIQUE nullable), `drive_folder_id` (nullable), `drive_path` (nullable), `drive_md5` (nullable), `drive_modified_at` (nullable), `storage_key` (nullable private Blob/local key), `title`, `level`, `subject`, `medium`, `board`, `edition`, `year`, `author`, `publisher`, `chapters_json`, `catalogue_meta_json`, `size_bytes`, `sync_status` (`'active' | 'missing' | 'pending_review'`), `publication_status` (`'draft' | 'published' | 'archived'`), `last_seen_at`, `reviewed_by_user_id`, `reviewed_at`, `created_at`, `updated_at`
- **New `drive_sync_runs`**:
  - `id`, `started_by_user_id`, `root_folder_id`, `status` (`'running' | 'paused' | 'completed' | 'failed'`), `cursor_json` (folder queue + `nextPageToken` for resumable chunked execution), `files_discovered`, `files_added`, `files_updated`, `files_marked_missing`, `error_summary`, `started_at`, `updated_at`, `completed_at`
- **New `questions`**:
  - `id`, `scope` (`'platform' | 'institute'`), `institute_id` (nullable FK), `level`, `subject`, `chapter`, `medium`, `board`, `textbook_edition`, `source_book_id` (nullable FK -> `library_books.id`), `source_page_ref`, `kind` (`'mcq' | 'short' | 'long'`), `prompt_text`, `options_json` (4 options for MCQ), `correct_answer`, `default_marks`, `difficulty` (`'easy' | 'medium' | 'hard'`, nullable), `review_status` (`'draft' | 'reviewed' | 'rejected'`), `is_legacy_import` (`BOOLEAN NOT NULL DEFAULT FALSE`), `created_by_user_id`, `reviewed_by_user_id`, `reviewed_at`, `review_note`, `created_at`, `updated_at`
  - Indexes on `(scope, institute_id, level, subject, chapter, medium, kind, review_status)`.

#### Phase 6 — Paper Patterns & Multi-Version Sets (`schema_version = 6`)
- **New `paper_patterns`**:
  - `id`, `scope` (`'personal' | 'institute' | 'platform'`), `owner_user_id`, `institute_id` (nullable), `name`, `level`, `subject`, `medium`, `board`, `exam_year`, `time_allowed`, `passing_percent`, `definition_json` (sections with compulsory/optional `attempt_count <= print_count`, uniform per-item marks or explicit marking rule, chapter weightings), `is_verified_board_pattern` (`BOOLEAN NOT NULL DEFAULT FALSE`), `created_at`, `updated_at`
- **New `paper_sets`**:
  - `id`, `owner_user_id`, `institute_id` (nullable), `pattern_id` (nullable), `version_count`, `generation_mode` (`'reviewed_only' | 'legacy_practice'`), `created_at`

#### Phase 7 — Custom Branding Profiles (`schema_version = 7`)
- **New `branding_profiles`**:
  - `id`, `scope_type` (`'user' | 'institute'`), `user_id` (nullable UNIQUE), `institute_id` (nullable UNIQUE), `display_name`, `address`, `contact_details`, `header_note`, `footer_text`, `logo_storage_key` (private Blob/local key for sanitized raster PNG/WebP), `logo_width`, `logo_height`, `watermark_enabled` (`BOOLEAN NOT NULL DEFAULT TRUE`), `watermark_mode` (`'logo' | 'text' | 'none'`), `watermark_text`, `watermark_opacity` (`REAL NOT NULL DEFAULT 0.06`, clamped `0.02..0.15`), `updated_at`, `updated_by_user_id`

---

## 4. Authorization & Tenant Isolation Model

### 4.1 Role Hierarchy
| Layer | Role | Capabilities | Explicit Restrictions |
| --- | --- | --- | --- |
| **Platform** | `super_admin` | All platform admin actions, assign/revoke `platform_admin`, manage billing settings & plans. | Cannot remove/suspend/demote the final active `super_admin`. |
| **Platform** | `platform_admin` | Manage users (invite/suspend/reactivate), memberships, institutes, payments, questions, patterns, Drive sync, audit logs. | Cannot promote to `super_admin` or disable final active platform admin. |
| **Platform** | `billing_reviewer` | View and review payment submissions (approve/reject/clarify), view receipts & billing audit logs. | Cannot edit questions, users' roles, or global billing config. |
| **Platform** | `content_reviewer` | Review/approve/reject questions, publish Drive library metadata, manage patterns. | Cannot access receipts, billing, or user management. |
| **Institute** | `owner` | Manage institute seats/members (`coordinator`, `teacher`), institute branding, shared templates, shared institute question/paper library, view institute subscription & payments. | Strictly isolated to own `institute_id`. Cannot grant any platform role. |
| **Institute** | `coordinator` | Manage institute shared question bank, templates, and shared papers; generate unlimited papers while institute plan is active. | Cannot remove owner or change billing/seats. |
| **Institute** | `teacher` | Generate papers in the institute workspace (using institute branding/templates/bank), save papers to institute or personal workspace per permission. | Cannot manage institute members or branding. |
| **Personal** | `user` | Personal workspace: Free quota (or own Premium Teacher plan), own saved papers, own personal branding (when Premium active), own payment history. | Cannot access other users' or institutes' resources. |

### 4.2 Safe Admin Bootstrap & Removal of Shared Password
- Replace `PTS_ADMIN_PASSWORD` runtime elevation with named account roles (`platform_role`).
- Provide an explicit CLI / one-time bootstrap mechanism (`scripts/bootstrap_admin.py` or `PTS_BOOTSTRAP_ADMIN_EMAIL` checked strictly when zero active `super_admin` rows exist) plus invitation/setup links (`auth_tokens` with `purpose='admin_invite'`) so no plaintext passwords are ever emailed or hardcoded.
- Keep `session` re-authentication / recent-auth check for high-risk admin actions (e.g., approving payments, changing roles, updating payment instructions).
- Enforce server-side authorization decorators (`@require_auth`, `@require_verified_email` where applicable, `@require_platform_role(...)`, `@require_institute_role(...)`) identically on HTML routes and `/api/v1/*` endpoints.

### 4.3 Tenant & Workspace Isolation Rules
1. Every paper, draft, pattern, branding profile, custom question, and payment carries explicit ownership (`owner_user_id` and nullable `institute_id`).
2. Active workspace context is selected explicitly (`personal` vs `institute:<id>`) and validated server-side against `institute_members WHERE institute_id=? AND user_id=? AND status='active'` AND `institutes.status='active'`.
3. Passing an arbitrary `institute_id` in form/JSON params where the caller is not an active member returns `403 Forbidden` (or `404` for resource probes to avoid leaking existence) and NEVER bypasses personal Free quotas.
4. Private files (payment receipts, branding logos, private Drive/Blob reference books) are streamed only through authorized server endpoints after verifying ownership/role — never exposed as public URLs or predictable paths.

---

## 5. Quota, Membership Timing & Concurrency Rules

### 5.1 Free Plan 30-Day Rolling Registration Cycle
- **Anchor:** `anchor = users.free_cycle_anchor_at` (UTC, set to `users.created_at` on signup).
- **Existing v1 Users Migration Rule:** Existing `users` rows have no `created_at` column. Migration `v2` adds `created_at` and `free_cycle_anchor_at` and backfills both to the migration execution UTC timestamp for all pre-existing accounts. Result: every existing account starts with a full 15-paper allowance for 30 days from migration, with all existing saved papers preserved.
- **Cycle Math (pure UTC, fixed 30 days = `2,592,000` seconds, never calendar months):**
  - `elapsed = max(0, (now_utc - anchor).total_seconds())`
  - `cycle_index = int(elapsed // (30 * 86400))`
  - `cycle_start = anchor + timedelta(days=30 * cycle_index)`
  - `cycle_end = cycle_start + timedelta(days=30)`
- **Credit Accounting:**
  - `used_credits = SUM(requested_credits)` over `generation_requests` for `(user_id, billing_mode='free_quota', cycle_start_at=cycle_start, status IN ('reserved', 'committed'))`.
  - Remaining = `max(0, 15 - used_credits)`. Unused credits never roll over to `cycle_index + 1`.
  - Upgrading to Premium/Institute and later expiring/downgrading **does NOT modify `free_cycle_anchor_at` or clear `generation_requests`** for the current cycle.
- **Cost & Zero-Cost Actions:**
  - Single new paper generation = **1 credit**; generating `V` versions (A/B/C) = **`V` credits** (displayed in UI before submit, reserved atomically before generation starts).
  - Reopening, saving, printing, downloading PDF/text/key, editing wording/marks/options/order = **0 credits**.
  - Replacing a single question inside an existing draft = **0 credits**, protected by a dedicated abuse-resistant rate limit (e.g., max 30 replacements/hour and max 100/day per user, plus max replacements per draft).

### 5.2 Atomic Quota Reservation & Idempotency Protocol
1. Client sends an `idempotency_key` (hidden token in generator form refreshed on page load + explicit `Idempotency-Key` header/field on JSON API).
2. Server opens a DB transaction and acquires `db().lock(f"quota:{user_id}")` (PostgreSQL `pg_advisory_xact_lock`, SQLite `BEGIN IMMEDIATE`).
3. If `(user_id, idempotency_key)` already exists in `generation_requests`:
   - `committed` -> return the already-created paper/set without charging again.
   - `reserved` -> return `409 Conflict` ("Generation already in progress").
   - `released` -> reject stale key or allow explicit new key retry.
4. Resolve active entitlement server-side (using `now_utc`, never trusting client flags or relying on a cron job):
   - Active Institute workspace with active Institute subscription (`expires_at > now_utc`) -> `billing_mode='institute'` (unlimited, subject to request-rate & per-paper size limits).
   - Active Personal Premium Teacher subscription (`expires_at > now_utc`) -> `billing_mode='premium_teacher'` (unlimited, subject to request-rate & per-paper size limits).
   - Otherwise -> `billing_mode='free_quota'`; verify `used_credits + requested_credits <= 15`, else reject with `402/429` structured quota error showing exact `cycle_end` in `Asia/Karachi`.
5. Insert `generation_requests(..., status='reserved')` and commit reservation transaction.
6. Run generation and persist immutable `paper_documents` + `paper_revisions`.
7. On success: mark `generation_requests.status = 'committed'`, `consumed_credits = requested_credits`.
8. On failure (validation error, shortage error, unexpected exception): mark `generation_requests.status = 'released'`, `consumed_credits = 0` so failed generations NEVER consume a credit. (Stale `reserved` records older than e.g. 5 minutes from a crashed worker are automatically excluded/reaped inside the locked check.)

### 5.3 Membership Timing & Manual Billing Transitions
- **Duration:** Exactly 30 days (`timedelta(days=30)`).
- **Early Renewal:** If current active subscription has `expires_at > approval_utc`, new `expires_at = current.expires_at + timedelta(days=30)`.
- **Renewal After Expiry:** If expired or none, `starts_at = approval_utc`, `expires_at = approval_utc + timedelta(days=30)`.
- **Remaining Days Display:** `0` when `expires_at <= now_utc`, else `math.ceil((expires_at - now_utc).total_seconds() / 86400)` (consistent, never negative), accompanied by exact formatted timestamp in `Asia/Karachi`.
- **Suspension vs Revocation:** Suspending a user sets `users.status = 'suspended'` and revokes sessions, without altering `subscriptions.expires_at`. Revoking membership is a separate audited action (`subscriptions.status = 'revoked'`, actor + reason + timestamp).
- **Duplicate Approval Prevention:** Approval transaction locks `payment:{submission_id}`, asserts `status == 'pending_review'` and `approved_subscription_id IS NULL`, creates/extends subscription, updates `payment_submissions.approved_subscription_id` (with `UNIQUE` constraint), and writes `payment_events` + `audit_events` atomically.

---

## 6. Specialized Technical Decisions (Urdu, Branding, Drive, Testing)

### 6.1 Professional Urdu Nastaliq Rendering (Phase 7)
- **Key Technical Finding:** ReportLab's standard `TTFont` does **not** perform OpenType GSUB/GPOS contextual Nastaliq shaping (diagonal glyph stacking, kashida/contextual ligatures). Merely registering a `.ttf` or running `arabic-reshaper` + `python-bidi` produces broken/overlapping Nastaliq output.
- **Planned Architecture:**
  - Bundle official **Noto Nastaliq Urdu** (Regular & Bold, SIL OFL 1.1) with its official `OFL.txt` license preserved in `src/punjab_test_studio/data/fonts/`.
  - Evaluate two Vercel-compatible shaping/PDF paths at the start of Phase 7 before coding:
    1. **Option A (Preferred if native wheels fit Vercel 250 MB limit):** `uharfbuzz` + `python-bidi` shaping into positioned PDF glyph runs (or `pymupdf` Story/HTML->PDF via MuPDF's built-in HarfBuzz+FriBidi engine — note `pymupdf` is already in `requirements-dev.txt` and ships self-contained wheels for Linux/Windows with full HarfBuzz/FriBidi/Noto Nastaliq support!).
    2. **Option B:** Dedicated HTML/CSS -> PDF rendering via WeasyPrint (requires Pango/Cairo system libraries, which are heavier on Vercel serverless than PyMuPDF/HarfBuzz).
  - **Verification Gate:** Phase 7 must visually render and inspect representative Urdu-only, English-only, and mixed Urdu/English + math/number PDF pages (rendered via PyMuPDF to PNG) and verify browser preview parity (`dir="rtl"`, `lang="ur"`, embedded `@font-face` Noto Nastaliq Urdu, generous Nastaliq line-height ~`2.2–2.6`).

### 6.2 Optional Blank Marking Table (Phase 7)
- Controlled by explicit generator toggle: **"Show marking table in paper header"** (`show_marking_table`, default `False`).
- Rendered identically in HTML preview and PDF header when enabled; omitted completely when disabled.
- Horizontal 5-column x 3-row grid:
  - Header: `"" | MCQs | Short Questions | Long Questions | Total`
  - Row 1: `Total Marks` + **4 strictly empty cells** (never auto-populated)
  - Row 2: `Obtained Marks` + **4 strictly empty cells**
  - Generous cell height (`>= 9–10 mm` in PDF, `>= 36 px` in preview) for teacher handwriting after printing.

### 6.3 Custom Branding & Logo Security (Phase 7)
- Accept PNG/JPEG/WebP only (reject SVG uploads to eliminate embedded script/XXE/SSRF vectors), verify magic bytes + decode via Pillow, enforce max file size (e.g. `<= 1 MB`) and pixel dimensions, re-encode/strip EXIF metadata to sanitized PNG before saving to private Blob/local storage.
- Never fetch remote logo URLs (eliminates SSRF).
- Snapshot branding metadata and logo reference into finalized papers so past papers never change if branding updates or Premium expires.

### 6.4 Google Drive Library Synchronization (Phase 5)
- **Integration:** Official Google Drive API v3 via least-privilege **Service Account** (`https://www.googleapis.com/auth/drive.readonly`) shared directly onto the target private Drive folder (`19dv241mY6lhMMCa6ARYEPdFe7C-SvgCv`). No requirement to make the folder public.
- **Chunked Resumable Sync:** Because Vercel serverless requests have short execution limits, `POST /api/v1/admin/drive/sync/step` executes one bounded paginated batch (e.g. 100 items or ~8 seconds budget), persists `cursor_json` in `drive_sync_runs`, and returns progress to the Admin UI until complete. Supports safe resume after interruption.
- **Data Hygiene:** Sync stores **metadata and `drive_file_id` only** in PostgreSQL (never copies 7.37 GB into Git or Vercel Blob). Missing files are marked `sync_status='missing'` rather than deleted, preserving old paper provenance. All Drive filenames/catalogue strings are treated strictly as untrusted data and escaped in UI/HTML/PDF.
- **Private Document Serving:** Authorized users/admins download Drive documents through an authenticated app endpoint that checks role/plan permissions and streams from Drive API (or returns bounded chapter/file streams respecting Vercel response size limits, with clear guidance for >4.5 MB PDFs on Vercel serverless).

### 6.5 Email Verification & Password Recovery (Phase 2)
- Pluggable mailer interface (`web/mailer.py`):
  - Production: HTTPS transactional email API (e.g., Resend/Postmark or SMTP over TLS) configured via env vars.
  - Tests: In-memory `FakeMailer` capturing messages; zero production email delivery in tests.
  - Local Development without credentials: Explicit dev-only outbox/log flow strictly gated by `FLASK_ENV == 'development'` and `not VERCEL` (hard-blocked in production).
- Single-use cryptographically random tokens (`secrets.token_urlsafe(32)`), stored only as SHA-256 hashes in `auth_tokens`, short TTL (e.g. 30 min password reset, 24 h verification, 72 h invite).
- Generic responses on signup/forgot-password to prevent account enumeration; rate-limited per IP and per normalized email.
- Password reset immediately revokes all existing sessions for that user.

---

## 7. Required Credentials & Business Configuration (Pending User Input)

No secrets, payment details, or prices are invented. The following items will be needed before the corresponding phases can enable live functionality:

| Needed Before | Item | Purpose / Notes |
| --- | --- | --- |
| **Phase 2 (Live Preview/Prod)** | Initial Super Admin email (`PTS_BOOTSTRAP_ADMIN_EMAIL`) | Identifies the initial platform administrator account safely. (Local dev/tests work without prod secrets.) |
| **Phase 2 (Live Preview/Prod)** | Transactional Email Provider credentials (`PTS_MAIL_PROVIDER`, API key / SMTP settings, verified `From` address on `edu.itonixsolutions.com`) | Needed for real verification, invite, and password reset emails. Phase 2 local dev/tests will use the safe dev-only / fake mailer until provided. |
| **Phase 3 (Enabling Checkout)** | Real plan prices & currency (Premium Teacher monthly price, Institute monthly price & seat tier pricing) | Checkout remains disabled by default until configured by admin in Billing Settings. |
| **Phase 3 (Enabling Checkout)** | Real manual payment instructions (Bank name, Account Title, Account/IBAN, JazzCash/EasyPaisa details, billing support contact) | Displayed to users during manual payment submission. |
| **Phase 5 (Live Drive Sync)** | Google Cloud Service Account JSON credentials (`PTS_GOOGLE_DRIVE_CREDENTIALS_JSON`) + Service Account granted Viewer access to Drive folder `19dv241mY6lhMMCa6ARYEPdFe7C-SvgCv` + confirmed `PTS_GOOGLE_DRIVE_FOLDER_ID` | Required for live synchronization against the private textbook folder. Phase 5 unit/integration tests will mock Drive API pagination/retries. |
| **Phase 8 (Preview & Release)** | Separate Preview & Production `DATABASE_URL` (Neon), `BLOB_READ_WRITE_TOKEN` (Vercel Blob), and `SECRET_KEY` (>=32 chars), plus explicit approval before production deployment | Preserves strict environment separation per `docs/MAINTENANCE.md`. |
| **Policy Decision (Phase 2)** | Existing accounts email-verification grace rule | Recommendation: mark pre-v2 accounts as `email_verified_at = NULL` with a non-blocking banner to verify email (so existing teachers are not locked out on day 1), while requiring verification for new signups / sensitive actions. Confirm if you prefer immediate verification or grace banner. |

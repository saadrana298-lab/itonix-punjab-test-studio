# ITONIX Test Studio v3 — Durable Implementation Checklist

> **Branch:** `feature/v3-phase8-release-verification` (version tag `v3.0.0-phase8-rc1`)  
> **Design Reference:** [V3_ARCHITECTURE_DESIGN.md](V3_ARCHITECTURE_DESIGN.md)  
> **Rule:** Execute one phase at a time; verify all tests and acceptance criteria before advancing. Do not publish to production without explicit user instruction.

---

## Current Status Summary
- **Active / Completed Phase:** Phase 8 — Release Verification (**LOCAL VERIFICATION COMPLETED**, tag `v3.0.0-phase8-rc1`; awaiting user approval & preview credentials for cloud rehearsal / production release)
- **Next Step:** User review & approval -> Preview Neon/Vercel rehearsal -> Explicit production release sign-off
- **Schema Version:** `7` (additive migrations v1 -> v7 implemented and verified)
- **Production Changes Made:** None (all branches/tags remain local; nothing pushed or deployed)

### Version Tags & Phase Rollback Map
| Phase | Branch | Git Tag | Scope |
|---|---|---|---|
| Phase 1–3 | `feature/v3-platform-upgrade` | `v3.0.0-phase3` | Architecture, Identity/RBAC, Institutes, Free/Premium/Institute Quotas & Manual Billing |
| Phase 4 | `feature/v3-phase4-paper-editing` | `v3.0.0-phase4` | Immutable Paper Snapshots, Draft/Finalized Editor, Optimistic Concurrency (`409`) |
| Phase 5 | `feature/v3-phase5-questions-drive` | `v3.0.0-phase5` | Structured Reviewed Question Bank, Shortage Reporting, Google Drive Library Sync |
| Phase 6 | `feature/v3-phase6-patterns-versions` | `v3.0.0-phase6` | Paper Pattern Builder (`Attempt any N of M`), Saved Templates, A/B/C Multi-Version Sets |
| Phase 7 | `feature/v3-phase7-branding-urdu-table` | `v3.0.0-phase7` | Custom Branding, Bundled Noto Nastaliq Urdu HarfBuzz PDF/RTL, Blank Marking Table |
| Phase 8 | `feature/v3-phase8-release-verification` | `v3.0.0-phase8-rc1` | Independent Security/Reliability Audit Fixes, Third-Party Audits, Runbooks, RC1 |

---

## Phase 1 — Baseline and Design (`COMPLETED`)
- [x] Inspect repository structure, Flask app factory, blueprints, core engine, templates, CSS brand identity, and static assets.
- [x] Verify existing hosting & deployment pipeline (`vercel.json`, `app.py`, `wsgi.py`, `.github/workflows/ci.yml`, `Dockerfile`, `docker-compose.yml`, `docs/MAINTENANCE.md`).
- [x] Verify existing database layer (`web/database.py`, `scripts/migrate.py`) and private Blob integration (`web/cloud_books.py`, `scripts/check_cloud.py`).
- [x] Verify existing question banks (`syllabus.json`: 9 levels / 68 subjects; `level_bank.json`: 43 keys / 1,012 MCQ / 1,009 short / 323 long; `books_catalog.json`: 124 entries) and confirm chapter/edition/medium/review gaps and silent generic fallback behavior.
- [x] Create isolated development branch `feature/v3-platform-upgrade` (matching CI `'feature/**'` trigger).
- [x] Run baseline test suite (`pytest -v`), `scripts/check_bank.py`, `bandit -r src -ll`, and `pip_audit -r requirements.txt --strict`.
- [x] Author architecture design, relational schema roadmap, authorization/tenant model, atomic quota & timing rules, and migration strategy in `docs/V3_ARCHITECTURE_DESIGN.md`.
- [x] Create this durable implementation checklist in `docs/V3_IMPLEMENTATION_CHECKLIST.md`.
- [x] Identify all required business inputs, credentials, and policy decisions without inventing secrets or pricing.

### Phase 1 Decisions Logged
1. Extend the existing Flask + dual SQLite/PostgreSQL (`psycopg`) architecture rather than rewriting.
2. Keep `schema_version` migrations strictly additive and backward-compatible with v1 `users` and `papers` tables.
3. Backfill pre-v2 `users` with `created_at` and `free_cycle_anchor_at` set to the Phase 2 migration UTC timestamp so existing teachers keep all saved papers and start with a clean 15-paper 30-day cycle.
4. Keep `.venv` local (Python 3.14.10 locally; CI validates Python 3.12 & 3.13).
5. Note `.gitignore` hygiene fix needed in Phase 2 (`.env*` at line 33 currently overrides `!.env.example` at line 10).
6. Note Urdu Nastaliq PDF rendering requires true OpenType HarfBuzz/FriBidi shaping (not naive ReportLab `TTFont`), to be finalized and visually verified in Phase 7.

### Phase 1 Baseline Test Results
- `pytest -v` (Python 3.14.10, SQLite): **75 passed, 8 skipped** (`tests/test_postgres.py` skipped because `PTS_TEST_DATABASE_URL` is not configured locally).
- `scripts/check_bank.py`: **PASS** — all 68 level/subject combinations fill `25 + 25 + 8` with valid answers.
- `bandit -r src -ll`: **PASS** — 0 Medium, 0 High findings (7 Low findings visible for review across 2,968 LOC).
- `pip_audit -r requirements.txt --strict`: **PASS** — No known vulnerabilities found.

### Phase 1 Known Limitations
- Local PostgreSQL integration tests (`tests/test_postgres.py`, 8 tests) were skipped because no local/preview `PTS_TEST_DATABASE_URL` is configured yet (Docker Desktop is available to run a local Postgres 17 container in Phase 2+).
- Google Drive folder `19dv241mY6lhMMCa6ARYEPdFe7C-SvgCv` live contents were not re-queried in Phase 1 because no Drive API credentials have been provided yet.
- Chrome DevTools MCP server is not connected in this workspace session; browser checks in later phases will need Chrome remote debugging enabled or Playwright/headless check if configured.

---

## Phase 2 — Identity and Permissions (`COMPLETED`)
- [x] Clean up `.gitignore` `.env*` / `!.env.example` ordering and update `.env.example` with Phase 2 config keys (no real secrets).
- [x] Add `schema_version = 2` migration: extend `users`, `sessions`, and `papers`; add `auth_tokens`, `institutes`, `institute_members`, `audit_events` (`web/database.py`, `scripts/migrate.py`).
- [x] Implement UTC time helpers (`web/time_utils.py`) with `Asia/Karachi` display formatting and SQLite/PostgreSQL parity.
- [x] Replace shared `PTS_ADMIN_PASSWORD` elevation with named platform roles (`super_admin`, `platform_admin`, `billing_reviewer`, `content_reviewer`, `user`), safe initial-admin bootstrap (`PTS_BOOTSTRAP_ADMIN_EMAIL` + `scripts/bootstrap_admin.py`), and last-active-admin safeguard (`web/permissions.py`).
- [x] Implement email verification, self-service password reset, and invite/setup links using cryptographically random single-use SHA-256 hashed tokens (`web/tokens.py`), enumeration protection, rate limits, and full session revocation on password reset (`web/auth.py`).
- [x] Implement pluggable mailer (`web/mailer.py`) with test `FakeMailer` (`mail_outbox`) and explicit dev-only outbox (`/dev/outbox`) hard-blocked in production and Vercel.
- [x] Build institute foundations (`web/institutes.py`): create institute, atomic seat limit enforcement, `owner`/`coordinator`/`teacher` membership, workspace switcher, and strict server-side tenant isolation on papers, members, and API parameters.
- [x] Build admin user/institute/audit UI & API (`/admin/users`, `/admin/institutes`, `/admin/audit`, `/api/v1/admin/*`, secret-scrubbed `web/audit.py`).
- [x] Write unit + security + PostgreSQL integration tests (`tests/test_phase2_identity.py`, updated `tests/test_security.py` & `tests/test_postgres.py`).

### Phase 2 Verification Results
- `pytest -v` (Python 3.14.10, SQLite): **80 passed, 10 skipped** (`53.79s`). The 10 skipped tests are the real-PostgreSQL tests in `tests/test_postgres.py` (including 2 new Phase 2 concurrency tests) because Docker Desktop daemon was not running and `PTS_TEST_DATABASE_URL` is not configured locally.
- `scripts/check_bank.py`: **PASS** (all 68 level/subject combinations fill 25 + 25 + 8).
- `bandit -r src -ll`: **PASS** — 0 Medium, 0 High findings across 4,823 LOC.

### Phase 2 Known Limitations
- Local PostgreSQL tests (`tests/test_postgres.py`, 10 tests) remain skipped until Docker Desktop is started or an isolated `PTS_TEST_DATABASE_URL` is provided; CI runs all 10 against PostgreSQL 17 automatically.
- Outbound email uses explicit `dev_outbox` locally until real SMTP credentials (`PTS_SMTP_*`, `PTS_MAIL_FROM`) are provided for preview/production.
- Existing v1 accounts receive a non-blocking email-verification banner on login so they are not locked out on upgrade.

---

## Phase 3 — Plans, Quotas and Manual Billing (`COMPLETED`)
- [x] Add `schema_version = 3` migration: `plans`, `billing_settings`, `subscriptions`, `payment_submissions`, `payment_events`, `generation_requests` (`web/database.py`), seeding paid plans with `billing_enabled=0` and `price_minor=NULL` until configured by admin.
- [x] Implement Free plan rolling 30-day cycle calculation (`web/billing.py`: registration-anchored, fixed 30 days, no calendar months, no rollover, upgrade/downgrade/revocation preserves cycle allowance).
- [x] Implement atomic quota reservation (`reserved` -> `committed` / `released`) with idempotency keys, stale-reservation reaping, and fair-use rate limits on both HTML `/generate` and `/api/v1/papers` (`web/routes.py`, `web/api.py`).
- [x] Implement server-side expiry checks, early-renewal stacking (+30d onto current expiry), post-expiry renewal (+30d from approval), suspension vs revocation separation, and audited complimentary grants (never fabricating payment records).
- [x] Implement manual billing flow (`web/billing.py`, `web/receipts.py`, `web/billing_routes.py`): admin-configurable prices & payment instructions (checkout gated until configured), price/currency snapshot, private receipt upload (magic-byte + Pillow/PDF validation, max 3.5 MB, private local/Blob storage), pending/approved/rejected/clarification review queue, duplicate approval (`409`) & reference-reuse prevention, user payment history & non-tax payment acknowledgement.
- [x] Build user billing/plan status dashboard (`/billing`, `/billing/payments/<id>/acknowledgement`, `/billing/receipts/<id>`, generator quota/cost strip) and admin billing/subscription dashboard (`/admin/billing`, `/api/v1/admin/billing/*`).
- [x] Write tests (`tests/test_phase3_billing.py`, extended `tests/test_postgres.py`): 15 ok / 16th rejected, exact 30-day cycle-reset boundary, concurrent requests near quota, idempotent retries, failed generation releasing credits, zero-cost reopen/save/download, expiry/renewal/revocation, duplicate approval rejection, private receipt isolation, institute unlimited generation & tenant isolation.

### Phase 3 Verification Results
- `pytest -v` (Python 3.14.10, SQLite): **87 passed, 12 skipped, 0 failed** (`84.92s`). The 12 skipped tests are the real-PostgreSQL tests in `tests/test_postgres.py` (including 2 new Phase 3 concurrency tests for quota boundary and duplicate payment approval) because Docker Desktop daemon is stopped and `PTS_TEST_DATABASE_URL` is unset locally.
- `bandit -r src -ll`: **PASS** — 0 Medium, 0 High findings across 6,405 LOC.
- `scripts/check_bank.py`: **PASS** — all 68 level/subject combinations fill 25 + 25 + 8.

### Phase 3 Known Limitations
- Paid plan checkout starts disabled with `NULL` prices and empty payment instructions by design until real prices and real bank/wallet details are entered by an admin in `/admin/billing`.
- Local PostgreSQL concurrency tests (`tests/test_postgres.py`, 12 tests) require Docker Desktop or an isolated `PTS_TEST_DATABASE_URL`; CI runs them automatically against PostgreSQL 17.
- Per-paper editing, persistent snapshots, and multi-version A/B/C credit charging are scheduled for Phases 4 and 6 (the atomic `requested_credits` field is already ready in `generation_requests`).

---

## Phase 4 — Paper Snapshots and Editing (`COMPLETED`)
- [x] Add `schema_version = 4` migration: `paper_documents` and `paper_revisions` (`web/database.py`), preserving full read compatibility for legacy `papers` rows and signed links.
- [x] Persist exact immutable paper snapshots on generation in both HTML `/generate` and JSON `/api/v1/papers` (`web/papers.py`, `web/routes.py`, `web/api.py`) so changing global question banks never alters existing papers.
- [x] Separate editable drafts from locked finalized papers (`status = 'draft' | 'finalized'`) with revision history (`paper_revisions`) and optimistic concurrency (`expected_revision` -> `409 Conflict` on stale write).
- [x] Implement teacher editor UI (`/paper/<public_id>/edit`, `templates/paper_edit.html`) & API (`/api/v1/documents/<public_id>`, `PATCH`, `/replace`, `/finalize`, `/revisions`): edit wording, instructions, per-question marks, MCQ options & synchronized answer keys, reorder questions, replace individual questions (0 credits + abuse-resistant rate limits: max 15/draft, 25/hour).
- [x] Track source question identity/provenance (`source_id`, `provenance`) and automatically mark teacher-edited questions as `modified: true, verified: false` (shown as a `.no-print` badge in preview/editor).
- [x] Keep marks, instructions, HTML preview, `.txt`, PDF, and answer keys synchronized (`core/rendering.py`, `web/pdf_export.py`, `templates/paper.html`), ensuring student PDFs never contain answer keys and all editing/reopening/download actions consume 0 credits.
- [x] Write tests (`tests/test_phase4_editing.py`, extended `tests/test_postgres.py`): bank-mutation immutability, wording/marks/MCQ answer sync, modified provenance flags, optimistic concurrency `409`, finalized lock, zero-credit edit/re-download, replacement rate-limit `429`, cross-user isolation, and PostgreSQL concurrent edit conflict.

### Phase 4 Verification Results
- `pytest -q` (Python 3.14.10, SQLite): **92 passed, 13 skipped, 0 failed** (`89.76s`). The 13 skipped tests are the real-PostgreSQL tests in `tests/test_postgres.py` (including 1 new Phase 4 concurrent optimistic-locking test) because Docker Desktop daemon is stopped and `PTS_TEST_DATABASE_URL` is unset locally.
- `bandit -r src -ll`: **PASS** — 0 Medium, 0 High findings across 7,430 LOC.
- `scripts/check_bank.py`: **PASS** — all 68 level/subject combinations fill 25 + 25 + 8.

### Phase 4 Known Limitations
- Individual question replacement currently draws from the existing `level|subject` banks (and procedural fallback when a bank runs short); strict chapter/medium/edition filtering and `reviewed_only` shortage reporting are scheduled next in Phase 5.
- Local PostgreSQL tests (`tests/test_postgres.py`, 13 tests) run automatically in CI on PostgreSQL 17 or locally once Docker Desktop / `PTS_TEST_DATABASE_URL` is provided.

---

## Phase 5 — Question Quality and Drive Library (`COMPLETED` · tag `v3.0.0-phase5`)
- [x] Add `schema_version = 5` migration: `library_books`, `drive_sync_runs`, `questions` (structured metadata + review workflow + institute scoping) in `web/database.py`.
- [x] Keep legacy bank entries explicitly separated (`legacy_practice` mode); structured questions start as `draft` and never auto-verify from source references alone (`web/questions_bank.py`).
- [x] Build question authoring & reviewer workflow (`draft` -> `reviewed` / `rejected`, reviewer ID, timestamp, note, audit log, role-restricted in `/admin/reviewed-questions` and `/api/v1/admin/reviewed-questions`).
- [x] Enforce strict chapter, medium, and textbook edition filtering; report exact shortages (`422` + credit released) in `reviewed_only` mode without silent generic filler.
- [x] Build admin Google Drive "Sync library" integration (`web/drive_sync.py`, `/admin/drive`, `/library/books/<id>/download`): Service Account `drive.readonly`, folder-restricted recursive paginated chunked sync, stable `drive_file_id` matching, new/changed/missing flagging (never deleting rows), inert catalogue metadata import, admin publish review, authorized private serving, untrusted-data sanitization.
- [x] Write tests (`tests/test_phase5_questions_drive.py`): reviewer role enforcement, strict chapter/edition filtering, `reviewed_only` shortage & credit release, Drive pagination, transient retry, interrupted-sync resume, changed/missing files, private document authorization.

### Phase 5 Verification Results
- `pytest -q` (Python 3.14.10, SQLite): **94 passed, 13 skipped, 0 failed**.
- `bandit -r src -ll`: **PASS** — 0 Medium, 0 High findings across 8,610 LOC.
- `scripts/check_bank.py`: **PASS**.

---

## Phase 6 — Patterns and Paper Versions (`COMPLETED` · tag `v3.0.0-phase6`)
- [x] Add `schema_version = 6` migration: `paper_patterns`, `paper_sets`, and additive `paper_set_id` / `version_label` columns on `paper_documents` (`web/database.py`).
- [x] Build Paper Pattern Builder (`web/patterns.py`, `/patterns`, `/api/v1/patterns`): objective/subjective sections, compulsory & "Attempt any N out of M" rules, required-attempt marks calculation, unequal-marks optional-question guard, syllabus-validated chapter allocations & weightings, time/metadata/exam-year, personal & institute saved templates.
- [x] Build multi-version A/B/C generation (`web/versions.py`): clear `VERSION A/B/C` identifiers, question-order & MCQ-option shuffling with strictly aligned per-version teacher answer keys, optional non-overlapping alternate reviewed questions, equivalent patterns & totals, independent immutable snapshots per version, and sibling-version switcher UI in `paper.html`.
- [x] Enforce live credit-cost preview (`index.html` + `app.js`) and atomic multi-credit reservation (`V` credits for `V` versions; failed versions release all reserved credits).
- [x] Write tests (`tests/test_phase6_patterns_versions.py`): attempt-count validation, unequal-marks guard, optional-question required-attempt marks, chapter allocation shortages, A/B/C answer-key alignment, alternate-question disjointness, and atomic multi-version quota reservation & rollback.

### Phase 6 Verification Results
- `pytest -q` (Python 3.14.10, SQLite): **97 passed, 13 skipped, 0 failed**.
- `bandit -r src -ll`: **PASS** — 0 Medium, 0 High findings across 9,452 LOC.
- `scripts/check_bank.py`: **PASS**.

---

## Phase 7 — Branding, Urdu and Marking Table (`COMPLETED` · tag `v3.0.0-phase7`)
- [x] Add `schema_version = 7` migration: `branding_profiles`, plus `show_marking_table` and `branding_snapshot_json` on `paper_documents` (`web/database.py`).
- [x] Implement custom branding (`web/branding.py`, `/branding`, `/api/v1/branding`, `/paper/<token>/logo`): display name, sanitized raster logo (PNG/JPEG/WebP only via Pillow re-encode, rejects SVG & remote URLs, private storage), address/contact, header/footer, watermark mode & opacity; Free papers retain ITONIX branding; expired Premium preserves settings and old snapshots while blocking new branded generation.
- [x] Bundle official **Noto Nastaliq Urdu** (`Regular` & `Bold`) + official SIL OFL 1.1 license (`NotoNastaliqUrdu-OFL.txt`) in `data/fonts/` and `web/static/fonts/`; implement HarfBuzz/FriBidi RTL + mixed Urdu/English/math PDF rendering via `pymupdf.Story` (`web/pdf_export.py`) and matching local `@font-face` RTL browser preview (`paper.html`, `brand.css`).
- [x] Implement optional **"Show marking table in paper header"** toggle (`index.html`, `paper.html`, `pdf_export.py`) rendering the exact horizontal table (`MCQs | Short Questions | Long Questions | Total` x `Total Marks` / `Obtained Marks`) with **all 8 numeric cells strictly empty** and generous handwriting space (omitted when disabled).
- [x] Visually inspect rendered English, Urdu Nastaliq, bilingual, and blank-marking-table PDF pages (PNG renders verified directly).
- [x] Write tests (`tests/test_phase7_branding_urdu_table.py`): logo validation (reject SVG & SSRF URL), tenant branding isolation, expiry gating & snapshot preservation, marking table toggle & strictly empty numeric cells (HTML & PDF table extraction), embedded Noto Nastaliq Urdu + Noto Sans PDFs.

### Phase 7 Verification Results
- `pytest -q`: **100 passed, 13 skipped, 0 failed** (verified after visual PDF fixes).
- `bandit -r src -ll`: **PASS** — 0 Medium, 0 High findings across 10,153 LOC.
- Visual PDF audit: Verified `urdu_marking_table_p1.png` and `english_marking_table_p1.png` directly — true Nastaliq shaping, isolated English/math runs, crisp blank marking table with zero prefilled values.

---

## Phase 8 — Release Verification (`LOCAL VERIFICATION COMPLETED` · tag `v3.0.0-phase8-rc1`)
- [x] Run independent adversarial security, reliability, and PostgreSQL/SQLite parity audit across all Phase 2–7 modules (`src/punjab_test_studio/web/`).
- [x] Remediate all 13 security/reliability findings + 5 hardening items and add 9 dedicated regression tests (`tests/test_phase8_release_hardening.py`):
  - Bounded `requested_seat_limit` (`1..500`) + prominent display in `/admin/billing`.
  - Allowlisted fields in `POST /api/v1/saved` (blocks Free-plan branding paywall bypass & unvalidated `section_rules` injection).
  - Fixed `replace_draft_question` in `reviewed_only` mode so it draws strictly from `query_reviewed_pool` and never injects legacy/procedural filler.
  - Fixed `query_reviewed_pool` SQL chapter filtering (removed pre-filter 500-row cap across chapters).
  - Synchronized optional-section `Attempt any N of M` marks during draft edits and guarded unequal marks.
  - Fixed multi-version alternate generation (`use_alternate_questions=True`) to satisfy all versions' explicit `chapter_allocations` first; wrapped `paper_sets` + `paper_documents` creation in a single atomic transaction; added HTML/API bounds validation in `generate_paper_set`.
  - Enforced scope-specific entitlement on branding edits (personal Premium cannot edit an unsubscribed institute's branding) and added PostgreSQL advisory lock on first branding save; caught `PIL.Image.DecompressionBombError` in logos & receipts.
  - Added `payment-ref` lock & pre-auth validation before file write in `resubmit_payment_clarification` and `submit_manual_payment`, plus `sub:` lock in `revoke_subscription`.
  - Revoked matching institute invite tokens on member removal and guarded `accept_invite` against cancelled/inactive institute invites without clobbering other institutes' invites.
  - Prevented Host-Header poisoning in `build_app_url` on cloud/Vercel deployments when `PTS_APP_BASE_URL` is unset.
  - Hardened Drive sync (`drive-sync:{run_id}` lock, visited-folder cycle & depth guard, `URLError` transient retry on catalogue downloads, safe filename fallback).
  - Fixed Urdu custom footer/watermark rendering in PyMuPDF via bundled Noto Nastaliq Urdu HTML boxes, fixed bilingual LTR/RTL direction, and added Section A MCQ `Attempt any` notices.
- [x] Run full local verification matrix (`pytest --cov`, `ruff`, `bandit -r src -ll`, `pip_audit -r requirements.txt --strict`, `scripts/check_bank.py`).
- [x] Verify `.env.example` completeness and bump package version to `3.0.0rc1` (`pyproject.toml`, `__init__.py`).
- [x] Finalize v3 backup, migration, cloud verification, and rollback runbooks in `docs/MAINTENANCE.md`.
- [ ] *(Requires user approval + credentials/preview env)* Push branch to GitHub to run GitHub Actions PostgreSQL 17 CI (`tests/test_postgres.py`, 13 tests) on Python 3.12 & 3.13.
- [ ] *(Requires user approval + preview Neon/Vercel env)* Rehearse `scripts/migrate.py` & `scripts/check_cloud.py` against an isolated preview Neon PostgreSQL database and verify preview Vercel deployment end-to-end.
- [ ] *(Requires explicit user approval)* Configure real plan prices, bank/wallet instructions, SMTP credentials, and Google Drive Service Account JSON, then promote to production.

### Phase 8 Verification Results
- `pytest --cov=punjab_test_studio --cov-report=term-missing -q` (Python 3.14.10, SQLite): **109 passed, 13 skipped, 0 failed** (69% overall statement coverage; 80–95% across core web/PDF/billing/snapshot modules). The 13 skipped tests are `tests/test_postgres.py` (Docker Desktop daemon stopped locally; runs automatically against PostgreSQL 17 in GitHub Actions).
- `ruff check --select E9,F src tests`: **PASS** — 0 syntax, undefined-name, or unused-import issues.
- `bandit -r src -ll`: **PASS** — **0 Medium, 0 High** findings across 10,490+ LOC.
- `pip_audit -r requirements.txt --strict`: **PASS** — No known vulnerabilities found (including `pymupdf==1.28.2`).
- `scripts/check_bank.py`: **PASS** — all 68 level/subject combinations fill 25 + 25 + 8 with valid answers.

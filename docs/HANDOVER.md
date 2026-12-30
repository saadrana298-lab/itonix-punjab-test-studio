# Phase 2 handover

Fetch origin first. Check git status on each laptop. Use a separate checkout if local changes exist. Fast-forward only when safe. Leave main, the agent branches and the Android preview branch intact.

PR 10 targets main. PR 11 supplies synthetic acceptance criteria for integration. The Android API preview adds sessions, authorized PDF downloads and reviewed replacement choices. It contains no native Android client. See [progress](MASTER_PROGRESS.md), [ledger](AGENT_ASSIGNMENTS.md), [verification](VERIFICATION_STATUS.md), [official evidence](OFFICIAL_SOURCES.md), [remaining tasks](REMAINING_TASKS.md) and [release gate](RELEASE_CHECKLIST.md).

Keep research files, private banks, answers, credentials and backups outside Git. Preserve the production practice variable. Use synthetic fixtures for tests and an isolated local PostgreSQL database for PTS_TEST_DATABASE_URL. Run `python -m pytest -q` and `node tests/board2027.cjs`. Do not treat practice labels as an official board determination.

The latest private working queue and paired page register supersede the recovery summaries. The verified recovery archive remains separate from the sibling Git checkout. Keep the corrected practice candidate and ledgers private. Use `scripts/review_evidence.py` offline with authorized records and edition metadata. Retain the original stable IDs and source files privately. The checker returns flags only. It grants no approvals. Reconcile flagged cases against the source before generating new material.

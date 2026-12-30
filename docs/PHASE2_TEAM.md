# ITONIX Phase 2 work queue

Work in separate clones or worktrees. Fetch origin and check git status first.
Keep existing laptop changes and feature/android-api-preview intact. Never force push.
Use feature/phase2-integration as the base for worker pull requests.
Only the manager prepares the final pull request to main.

## UI-1 | Codex account 2 | feature/codex-agent-2

1. Reproduce mobile layout and print issues in the Board 2027 builder with synthetic data.
   Check 360px Android and desktop, English and Urdu, long options and mixed numbers.
2. Fix confirmed problems in web/static/board2027.html, .css and .js under
   src/punjab_test_studio. Keep marks, selection rules and API contracts unchanged.
3. Check keyboard navigation, RTL alignment, clipped text, page breaks and answer visibility.
   Add regression coverage in tests/board2027.cjs and run node tests/board2027.cjs.
4. Report observed results by device and language. Label emulated checks accurately.
   If no defect reproduces, submit coverage and list any untested devices.

## QA-1 | Antigravity via manager | feature/antigravity-qa

- Design synthetic duplicate and bilingual evidence tests for all subjects.
- Review missing translations, unit mismatches, answer consistency and repeated prompts.
  Flag possible duplicates for review. Preserve distinct equations and shared passages.
- Manager runs private batches locally, tracks unresolved IDs privately and reviews
  proposals before committing sanitized tests or reports. No direct deployment.

## INT-1 | Codex account 1 | feature/phase2-integration

- Own backend, authentication, paper patterns and release decisions.
- Reconcile the Pakistan Studies flagged set and each remaining subject against
  the relevant English and Urdu editions. Record edition, page and decision privately.
  For language-specific material document applicability. Hold missing evidence.
- Reconcile marks, choices and exclusions with official PECTAA and BISE Lahore
  notifications by exam year. Keep practice material distinct from verified content.
- Review both worker diffs, resolve conflicts, run the full Python suite and
  node tests/board2027.cjs. Check CI including database tests and authenticated
  preview generation, save, reopen and PDF export. Record blockers before release.
- Review the final diff against main, retain a rollback commit reference and
  verify production after an approved release. Never publish unverified questions.

## Handoff

Use the task ID in the PR title. Include base SHA, changed files, tests and results,
remaining blockers and review requests. Use PR status to track progress. Avoid
parallel edits outside assigned files. Do not merge worker branches into main.
Keep question banks, answers, textbook scans, user data, local settings and secrets
out of Git, logs, issues, screenshots and PRs. Use synthetic fixtures only.

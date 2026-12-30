# Release checklist

- [x] Compare integration and QA PR heads, preserve Android preview history.
- [x] Run Node, Python and isolated PostgreSQL checks.
- [x] Check Chrome mobile and desktop layouts using synthetic content.
- [x] Re-run all 841 checks from a fresh clone. Confirm the private candidate fills all slots and hides solutions during print.
- [x] Resolve [Pillow advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) and pass strict pip-audit, Bandit and GitHub quality gate. Pillow and ReportLab removed. No advisory suppression.
- [x] Reconcile recovered batch IDs and recorded source hashes.
- [ ] Confirm current textbook evidence before any textbook-verified release. The independent practice replacements carry no textbook approval. Keep retired records on hold.
- [x] Exercise production practice generation and the local candidate separately in both language modes.
- [x] Access the protected Vercel deployment using an authorized team session. Verify preview sign-in, generation, saving, reopening and printing with approved data.
- [x] Verify automatic delivery of the branch-scoped Grade 10 practice bank on protected preview. Compare all 350 records with the private manifest, check guest denial, then test every subject in both modes without a file import.
- [x] Run `python scripts/check_mobile_board.py` with Playwright and Chrome installed. This is a touch emulation test.
- [ ] Check a physical Android device. Sign in to the protected preview in Chrome, open `/static/board2027.html`, confirm automatic loading, switch to Urdu, edit one entry, rotate the screen and use Print → Save as PDF. Verify that answers remain hidden and signing out prevents another bank request.
- [ ] Confirm production authorization and rollback target. Preserve prior Vercel deployment and all environment settings.

Do not promote this branch while checks are open. The observed main baseline is `9e5379b`. Confirm the current production deployment before promotion. For rollback, restore the verified last healthy deployment and repeat health, authentication and PDF checks. No migration is planned.

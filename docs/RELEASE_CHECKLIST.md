# Release checklist

- [x] Compare integration and QA PR heads, preserve Android preview history.
- [x] Run Node, Python and isolated PostgreSQL checks.
- [x] Check Chrome mobile and desktop layouts using synthetic content.
- [x] Re-run all 841 checks from a fresh clone. Confirm the private candidate fills all slots and hides solutions during print.
- [ ] Resolve [Pillow advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) and pass strict pip-audit, Bandit and GitHub quality gate. No advisory suppression.
- [x] Reconcile recovered batch IDs and recorded source hashes.
- [ ] Reconcile the private review queue, confirm current textbook and scope evidence.
- [x] Exercise production practice generation and the local candidate separately in both language modes.
- [ ] Access the protected Vercel deployment using an authorized team session. Verify preview sign-in, generation, saving, reopening and printing with approved data. Check a physical Android device.
- [ ] Confirm production authorization and rollback target. Preserve prior Vercel deployment and all environment settings.

Do not promote this branch while checks are open. The observed main baseline is `9e5379b`. Confirm the current production deployment before promotion. For rollback, restore the verified last healthy deployment and repeat health, authentication and PDF checks. No migration is planned.

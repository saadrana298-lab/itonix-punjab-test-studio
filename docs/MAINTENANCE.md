# Maintenance and release process

## Storage and environments

Local installations use SQLite. Vercel uses Neon PostgreSQL for accounts, sessions,
rate limits, saved papers, custom questions and book metadata. Reference PDFs use
private Vercel Blob storage. Production and preview/development have separate
databases, file stores and signing keys. Production functions and storage use sin1.
The app refuses to run on Vercel without a durable database and stable signing key.

## Checks

Every push to main and every pull request runs the backend, authentication,
security and PDF tests on Python 3.12 and 3.13, plus a question-bank structure check.
Each CI test job starts an isolated PostgreSQL 17 service and runs real persistence,
ownership, session revocation, concurrency and transaction rollback tests.
The security job audits pinned runtime dependencies and blocks medium/high Bandit
findings. Low-severity findings remain visible in Bandit's output and require
review; they are not a claim that the application is vulnerability-free.
Weekly runs recheck dependencies against newly published advisories.
Dependabot proposes Python dependency and GitHub Action updates weekly.

## Vercel release pipeline

1. Create a branch, make changes, and open a pull request.
2. Wait for the `Quality gate` check. A GitHub branch rule requiring it is also
   recommended; that optional repository rule is not configured by this code.
3. Vercel's connected Git integration creates preview deployments.
4. The configured Vercel `GitHub quality gate` deployment check requires the
   GitHub Actions job named `Quality gate` before production alias assignment.
5. Verify the preview, including saved-paper ownership and PDF export.
6. Merge the reviewed change. Vercel builds main and assigns the production
   domain only after the required checks pass.

The workflow files alone do not enforce these project settings. When moving to a
new Vercel project, recreate the production check with source `git-provider`,
provider `github`, external check name `Quality gate`, requires `none`, blocking
stage `deployment-alias`, target `production`, and timeout 1800 seconds.
No Vercel deployment token belongs in source control. Native Git integration
avoids storing a personal Vercel token in GitHub Actions.

## Schema changes and cloud verification

`scripts/migrate.py` applies the additive version 1 schema and is safe to repeat.
It requires DATABASE_URL and serializes migration runners. Cloud application
startup does not create tables or silently switch to a local database.

After linking the intended Vercel project, pull development values into ignored
`.env.local`. Never print that file or commit it. In PowerShell, use the current
Vercel CLI and the project's Python environment:

```powershell
vercel env pull .env.local --yes
python -m pip install -r requirements-dev.txt python-dotenv
python -m dotenv -f .env.local run -- python scripts/migrate.py
python -m dotenv -f .env.local run -- python scripts/check_cloud.py
```

The storage check creates one temporary PDF and metadata row, verifies the exact
download and anonymous-access denial, and removes both afterward. Use preview
credentials for this check. Run the pytest suite against an isolated Postgres
database by setting PTS_TEST_DATABASE_URL; each test creates and removes only its
own uniquely named schema. Never point that variable at production.

For an approved schema change, pull production values into ignored
`.env.production`, then run only the migration command with that file. Apply
backward-compatible changes before promoting the application. Do not automatically
run destructive migrations from preview builds or unreviewed pull requests.

## Data and recovery

Keep production and preview databases separate. Never test against real user data.
Back up durable data before a schema change. Keep schema migrations compatible
with both the old and new application during a rollout. Rolling back application
code does not roll back the database.

For a local installation, back up the configured data directory while writes are
paused, including studio.sqlite3, the session key and uploaded books.
For Vercel, export database backups with pg_dump using a protected connection
configuration. Copy important reference PDFs to a separate backup location.
Free-plan retention and recovery options can be limited. A restore drill and an
automated backup schedule still need to be set up for business operation.

For a failed release, select the last known-good deployment in Vercel and roll
back. Verify sign-in, generation, saving and PDF download afterward. Investigate
the failure and restore normal promotion only after the fix passes checks.

## Security and content maintenance

Review Dependabot pull requests, dependency audit failures, and authentication
failures promptly. Rotate exposed secrets; invalidate affected sessions.
The product currently has no email verification or self-service password recovery.
Teacher review of question accuracy and syllabus alignment remains necessary.
Cloud uploads must be smaller than 4 MB, including multipart overhead. Split
larger PDFs into chapters. Uploaded books are references; extraction is not automatic.

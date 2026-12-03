# Maintenance and release process

## Current deployment status

The checked-in application currently supports a persistent server with SQLite.
Vercel production deployment is pending GitHub account linking and durable cloud
storage provisioning. Do not deploy this edition with a temporary SQLite database:
that would lose accounts and saved papers across restarts and deployments.

## Checks

Every push to main and every pull request runs the backend, authentication,
security and PDF tests on Python 3.12 and 3.13, plus a question-bank structure check.
The security job audits pinned runtime dependencies and blocks medium/high Bandit
findings. Low-severity findings remain visible in Bandit's output and require
review; they are not a claim that the application is vulnerability-free.
Weekly runs recheck dependencies against newly published advisories.
Dependabot proposes Python dependency and GitHub Action updates weekly.

## Intended Vercel release pipeline

1. Create a branch, make changes, and open a pull request.
2. Require the `Quality gate` check on main using a GitHub branch rule.
3. Once Vercel is linked, use Git integration for preview deployments.
4. Configure Vercel Deployment Checks to require `Quality gate` for production.
5. Verify the preview, including saved-paper ownership and PDF export.
6. Merge the reviewed change. Vercel builds main and assigns the production
   domain only after the required checks pass.

The workflow files alone do not enforce branch rules or Vercel deployment checks;
those account/project settings must also be configured and verified.
No Vercel deployment token belongs in source control. Native Git integration
avoids storing a personal Vercel token in GitHub Actions.

## Data and recovery

Keep production and preview databases separate. Never test against real user data.
Back up durable data before a schema change. Keep schema migrations compatible
with both the old and new application during a rollout. Rolling back application
code does not roll back the database.

For a local installation, back up the configured data directory while writes are
paused, including studio.sqlite3, the session key and uploaded books.
For Vercel, use the managed database and object-storage provider's backup/restore
features once provisioned. Perform an actual restore drill before relying on them.

For a failed release, select the last known-good deployment in Vercel and roll
back. Verify sign-in, generation, saving and PDF download afterward. Investigate
the failure and restore normal promotion only after the fix passes checks.

## Security and content maintenance

Review Dependabot pull requests, dependency audit failures, and authentication
failures promptly. Rotate exposed secrets; invalidate affected sessions.
The product currently has no email verification or self-service password recovery.
Teacher review of question accuracy and syllabus alignment remains necessary.

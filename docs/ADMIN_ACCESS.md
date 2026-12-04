# Admin workspace

Open `/admin/` after signing in with your ordinary teacher account. Enter the
separate admin password provided by the site owner. There is no default password
and signing up does not grant admin access. Anyone with a signed-in account and
the shared admin password can unlock this workspace; share it only with trusted
administrators.

The overview shows live totals for custom questions, available reference PDFs,
catalog titles and added books. These totals describe the shared content library,
not individual teachers' private saved papers.

Use **Question library** to select a class and subject, add MCQs, short or long
questions, paste multiple questions or delete an entry. Added questions join the
generation bank automatically; review the question and correct answer first.

Use **Reference books** to register book details, upload a PDF, search or filter
the catalog, download available files or delete manually added references.
Cloud uploads must be smaller than 4 MB including request overhead. PDF upload
does not extract questions automatically.

**Lock admin** closes admin access for the current device while keeping the
teacher account signed in. It rotates the session and revokes the old elevated
cookie on the server. Other devices remain signed in independently. **Sign out**
closes both teacher and admin access for the current device.

## Owner setup

The server reads `PTS_ADMIN_PASSWORD`. If absent, the admin login displays a
disabled page and rejects access. On Vercel, set it as a production Secret and
redeploy. Use a different value for any preview environment. Do not add this
password to source control, screenshots, release archives or shared demo data.

For local use, configure it in your ignored `.env` file and restart the app.
See `docs/MAINTENANCE.md` for the tested GitHub-to-Vercel release process.

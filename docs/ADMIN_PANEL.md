# Admin Panel

Open **http://127.0.0.1:5000/admin** after starting the app
(`python run.py`). The Admin Panel manages the books folder and
everything added by hand.

## Sections

- **Dashboard** — books folder location, how many books are in the
  catalog, how many PDF files are actually present in the folder,
  how many books / questions were added manually, and the
  *Import all books from a local folder* form.
- **Books** (`/admin/books`) — every book in the catalog plus every
  manually added book, filterable by level and search text. Each row
  shows the exact path the PDF belongs at inside `books/`, its size,
  and whether the file is **Present** or **Not in folder**. Present
  files can be downloaded; manual books can be deleted.
  The *Add a book manually* form registers a new book — attach a PDF
  and it is stored in `books/manual/`.
- **Manual questions** (`/admin/questions`) — pick a level + subject,
  then add one question at a time (MCQ with 4 options and the correct
  answer, short, or long) or bulk-paste many. Manual questions are
  saved to `books/custom_questions.json` and merged into paper
  generation automatically.

## JSON API

The same features exist under `/api/v1/admin/` — `summary`,
`books` (GET/POST), `books/upload` (multipart), `books/import`,
`books/<id>` (DELETE), and `questions` (GET/POST/DELETE). See
`src/punjab_test_studio/web/admin.py` for the exact shapes.

## Password

Admin access is disabled unless `PTS_ADMIN_PASSWORD` is configured.
Sign into an ordinary account first, then enter the additional admin password.
API requests require that authenticated session. State-changing requests must
also supply `X-CSRF-Token` from the signed-in page's `csrf-token` meta tag.
The former `X-Admin-Password` header is not supported.

Web import from server folders is disabled by default. Use
`scripts/import_books.py` locally for bulk imports. Logging out revokes the
current session on the server, including its admin access.

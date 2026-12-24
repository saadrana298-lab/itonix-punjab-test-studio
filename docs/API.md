# API reference — `/api/v1`

Responses are JSON except for PDF downloads and empty 204 responses. Errors are `{"error": "..."}` with a
matching HTTP status (400 for bad input, 404 for a missing saved
test).

## Android session contract

Use one HTTPS cookie jar per account. Honor Set-Cookie on every response,
keep persistent cookies in OS-protected storage and exclude credentials,
cookies, CSRF tokens and paper contents from logs.

1. GET `/auth/session` returns `{"authenticated":false,"csrf_token":"..."}`
   for a new client. Retain the cookie and send the token as
   `X-CSRF-Token` on **every** POST, PATCH, PUT and DELETE, including login.
2. POST `/auth/signin` with JSON string fields `email` and `password` (200),
   or POST `/auth/signup` with those fields plus `name` (2–80 characters)
   and `confirm_password` (201). Passwords for registration must be 12–128
   characters. Both successes return the session shape with authenticated
   true. Replace the old cookie and CSRF token before further requests.
3. GET `/me` returns user, memberships, workspace and entitlement. Display
   `entitlement.plan_name`, `unlimited` and `free_remaining`. Refresh after
   generation or POST `/workspace/switch`. GET `/billing/status` provides
   billing details. The server enforces credit limits.
4. POST `/auth/signout` revokes this session (204). Clear local account
   state. Sessions expire server-side after eight hours. On protected-route
   401, bootstrap a fresh session and prompt for sign-in.

Handle 400 for invalid input or stale CSRF, 401 for invalid credentials,
403 for inactive accounts and 429 for throttling. Web and JSON sign-in and
registration share the same limit of 20 attempts per IP per 15 minutes.

## Android paper workflow

- Read levels, subjects and chapters. For reviewed content, GET
  `/question-availability?level=9&subject=Computer%20Science` with optional
  `medium` and `edition`. The response maps chapter names under `chapters`
  to mcq, short and long counts. Zero means no reviewed items in that scope.
- POST `/papers` with a unique `Idempotency-Key` per intended generation.
  Reuse the key only for retries of the same request. A completed replay
  returns 200 with `X-Idempotent-Replay: 1`. Handle 402 with `entitlement`,
  409 for conflicting requests and 422 with `shortages` for insufficient
  reviewed questions. Use `generation_mode` set to `reviewed_only` for
  textbook-specific work. Never silently substitute legacy practice.
- Keep the returned `public_id` or each entry's `public_id` in `versions`.
  GET `/documents` lists workspace documents. GET `/documents/{public_id}`
  provides the current paper and answer key. GET
  `/documents/{public_id}/paper.pdf` with the same cookie downloads the
  current paper as application/pdf. Missing or inaccessible documents
  return 404. Keep downloaded files private until the user shares them.

## Endpoints

| Method | Path | Description |
| --- | --- | --- |
| GET | `/health` | `{"status": "ok", "service": ..., "version": ...}` |
| GET | `/levels` | All 9 levels with labels and boards |
| GET | `/subjects?level=9` | Subjects of a level |
| GET | `/chapters?level=9&subject=Physics` | Chapters of a subject |
| GET | `/presets` | mixed / mcq / short / long count presets |
| POST | `/papers` | Generate a paper |
| GET | `/saved` | The saved-tests library |
| POST | `/saved` | Save a paper (`{"paper": {...}}`) |
| DELETE | `/saved/<index>` | Remove a saved paper |

## POST /papers

Request body (all fields optional except the intent):

```json
{
  "level": "9",
  "subject": "Mathematics",
  "chapters": ["Real Numbers", "Logarithms"],
  "mcq_count": 25, "short_count": 25, "long_count": 8,
  "mcq_marks": 1, "short_marks": 2, "long_marks": 5,
  "school": "The Punjab School",
  "title": "Phase Test",
  "board": "Lahore Board",
  "medium": "English Medium",
  "time_allowed": 90,
  "passing": 40
}
```

Rules:

- `chapters` omitted or empty = full syllabus.
- Counts are capped at 100 MCQs, 100 short and 40 long questions;
  out-of-range or non-numeric values return 400.
- Unknown level/subject combinations return 400 with the valid
  options in the message.
- Only-MCQs / only-short / only-long papers: set the other counts
  to 0.

Response:

```json
{
  "paper": { "...": "the paper dict (see ARCHITECTURE.md)" },
  "paper_text": "print-ready questions-only text",
  "answer_key": "the separate MCQ answer key text"
}
```

## Examples

```bash
curl http://127.0.0.1:5000/api/v1/levels

curl -X POST http://127.0.0.1:5000/api/v1/papers \
  -H 'Content-Type: application/json' \
  -d '{"level":"alevel","subject":"Mathematics","mcq_count":25,"short_count":0,"long_count":0}'
```

### Mobile builder

GET `/me` includes boolean `reviewed_only`. Hide legacy practice when
true or absent. GET `/documents/{public_id}/alternatives?kind=mcq` returns
up to 20 eligible reviewed choices as `{"choices":[{"id":123,"text":"…"}]}`.
Use mcq, short or long. The caller needs editing access to a reviewed
draft with replacements remaining. The server excludes questions already
present in that section.

POST `/documents/{public_id}/replace` with integer `expected_revision`,
`kind`, zero-based `index` and optional integer `question_id`. Omit the
ID for automatic replacement. The server rechecks eligibility and returns
the new document, paper and answer key. Reload the draft on 409.

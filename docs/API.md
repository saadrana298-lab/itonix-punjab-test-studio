# API reference — `/api/v1`

All responses are JSON. Errors are `{"error": "..."}` with a
matching HTTP status (400 for bad input, 404 for a missing saved
test).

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

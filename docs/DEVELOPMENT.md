# Development guide

## Setup

```bash
make dev          # venv recommended: python -m venv .venv
make test         # pytest — catalog, generators, engine, storage,
                  # API and web flows
make check-bank   # audit: all 68 level/subject banks fill 25+25+8
make web          # run the web app locally
make cli          # run the terminal interface
```

## Extending the banks

Banks are data, not code — edit the JSON files in
`src/punjab_test_studio/data/`:

- **New chapter** → add it to the subject's list in `syllabus.json`.
- **New curated questions** → add to `level_bank.json` under
  `"<level>|<Subject>"` (or the shared `question_bank.json` under
  `"<Subject>"`). Shape: `{"mcq": [[text, [options], answer], ...],
  "short": [text, ...], "long": [text, ...]}`.
- **Reuse a bank for another level** → add an alias in
  `bank_alias.json` instead of copying questions.
- **New definitions for the generators** → add `[term, definition]`
  pairs to `subject_defs.json`; the procedural generators turn them
  into MCQs, short and long questions automatically.

After any bank edit, run `make check-bank` and `make test`.

## Adding a level or subject

1. Add the level to `syllabus.json` with its subjects and chapters.
2. Register its label and position in `core/constants.py`
   (`LEVEL_LABELS`, `LEVEL_ORDER`). Cambridge levels must use the
   `olevel` / `igcse` / `alevel` naming pattern checked by
   `core/catalog.py:is_cambridge`, or extend that function.
3. Give each subject a bank, an alias, or definitions (above).
4. Run `make check-bank`.

## Adding an interface

Shells import only from `punjab_test_studio.core`. Follow the
pattern of `interfaces/cli.py`: gather options, call
`generate_paper`, render with `paper_text` / `key_text`, persist
with `core.storage`.

## Code layout rules

- Core never imports Flask, Tkinter or IPython.
- Interfaces never re-implement generation or marks logic.
- Papers are always questions-only; answer material only ever
  travels through `key_text` / the API's `answer_key` field.

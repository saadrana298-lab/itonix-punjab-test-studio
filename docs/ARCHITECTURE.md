# Architecture

## Principle: one core, many shells

Every interface is a thin shell over `punjab_test_studio.core`.
No shell contains generation logic, so the web app, the API, the CLI,
the GUI and the notebook can never drift apart.

```
            ┌─────────────┐   ┌─────────────┐   ┌─────────────┐
            │  Web (HTML) │   │  JSON API   │   │ CLI / GUI / │
            │  routes.py  │   │   api.py    │   │  Notebook   │
            └──────┬──────┘   └──────┬──────┘   └──────┬──────┘
                   └────────────┬────┴─────────────────┘
                                ▼
                    punjab_test_studio.core
              catalog · generators · engine · rendering
                            storage · data
                                ▼
                     data/*.json (the banks)
```

## Core modules

| Module | Responsibility |
| --- | --- |
| `core/data.py` | Loads the five JSON banks once at import. |
| `core/catalog.py` | Levels, boards (Punjab vs CAIE), subjects, chapters. |
| `core/constants.py` | Level labels/order, board lists, presets. |
| `core/generators.py` | Bank lookup order (level bank → alias → shared bank → chapter fallback) and the procedural generators: fresh-number Maths/Statistics problems and definition-bank questions. |
| `core/engine.py` | `fill_pool` tops any pool up to the requested counts without duplicates; `generate_paper` validates input, assembles the paper dict and computes total marks. |
| `core/rendering.py` | Print-ready plain text for the paper (questions only) and for the separate answer key. |
| `core/storage.py` | The saved-tests library: one JSON file, path resolved from the environment. |
| `core/helpers.py` | Random helpers shared by the generators. |

## The paper dict

`generate_paper` returns a plain dict — the single contract every
shell renders from:

`school, title, board, medium, cls, clsLabel, subject, chapters,
marks, time, passing, mcqMarks, shortMarks, longMarks,
mcqs[{text, options, answer}], shorts[str], longs[str], notes`.

## Data files

| File | Contents |
| --- | --- |
| `data/syllabus.json` | 9 levels → subjects → chapter lists |
| `data/level_bank.json` | Curated bank per `level\|subject`; since 2.2.0, 23 entries are built from downloaded textbooks in new-syllabus editions only (Class 9 Physics/English/Computer Science/Biology, Class 10 Chemistry, Class 11 Chemistry/English, Class 12 Physics/Chemistry/Biology/English, IGCSE + O Level Physics/Chemistry/Biology/Computer Science, A Level Physics/Chemistry/Biology/Computer Science); the old-edition Class 9 Chemistry (2006) and Class 9 Mathematics (General Group) banks were removed in 2.2.0 — see the README's "Book-based banks" section for the full coverage labelling |
| `data/question_bank.json` | Shared curated bank per subject |
| `data/bank_alias.json` | `level\|subject` keys reusing another bank (e.g. ICS Maths → Class 11 Maths) |
| `data/subject_defs.json` | Definition banks feeding the procedural generators |

## Web layer

`web/app.py` is an application factory (`create_app`), so tests and
production build isolated apps. Two blueprints: `routes.py` (HTML)
and `api.py` (JSON, mounted at `/api/v1`). Generated papers are kept
in a small in-memory store keyed by an unguessable token for the
paper/download/save flow; the durable library is the JSON file from
`core/storage.py`. Configuration is environment-driven
(`config.py`); there is no database to provision.

## Scaling notes

The core is stateless per call and the banks are read-only, so the
web tier scales horizontally behind any WSGI server. The two
stateful pieces are deliberately simple — the in-memory paper store
(per-process; swap for Redis/a database if you run many workers and
need cross-worker paper links) and the JSON saved-tests file
(single-writer; swap `core/storage.py` for a database layer when
multi-user saving is needed). Both swaps are contained: shells only
call the core API.

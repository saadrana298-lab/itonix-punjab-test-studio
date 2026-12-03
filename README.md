# Itonix Punjab Test Studio

Flask paper generator with Itonix Solutions branding, sign-up/sign-in, private
saved-paper libraries, and downloadable A4 PDFs with a faint logo watermark.

**Start here:** [Windows setup and current limitations](START_HERE.txt) ·
[Maintenance and deployment pipeline](docs/MAINTENANCE.md).

**Hosting:** local installations use SQLite. Vercel uses managed PostgreSQL for
accounts, sessions, saved papers and custom questions, plus private Blob storage
for reference PDFs. Production and preview resources are separate. Cloud uploads
are limited to files smaller than 4 MB. See the maintenance guide for migration,
deployment and recovery commands.

**Paper format:** general Matric practice layout for Classes 9 and 10, with
configurable marks, time and question counts. It is not an official BISE Lahore
paper or a verified subject/year pairing scheme. Teachers must review generated
questions for accuracy and syllabus relevance. English-medium PDF export is supported.

**Security:** passwords are hashed, sessions can be revoked, requests use CSRF
protection, and saved papers are private to their owner. Email verification and
self-service password recovery are not included. Admin is disabled by default.

The original project reference below describes the inherited question banks and
interfaces; the current setup guide takes precedence where behavior has changed.

---

A test paper generator for Punjab boards and
Cambridge (CAIE) levels — a installable Python package with a web
app, a JSON REST API, a terminal CLI, a desktop GUI and a Jupyter
notebook, all built on one shared core.

**Levels:** Class 9 · Class 10 · Class 11 · Class 12 · ICS Part 1 ·
ICS Part 2 · O Level · IGCSE · A Level

**Boards:** Lahore, Gujranwala, Faisalabad and the other Punjab
boards for the school levels; Cambridge Assessment (CAIE) is selected
automatically for O Level, IGCSE and A Level.

## Features

- **Book-based banks for 37 subjects — new-syllabus editions only.**
  Class 9 Physics, Chemistry (OCR), English, Computer Science and
  Biology (OCR); Class 10 Physics, Biology, English (all OCR),
  Chemistry, Mathematics (OCR) and Pakistan Studies (OCR);
  Class 11 Physics, Biology, Mathematics and Computer Science
  (all OCR), Chemistry and English; Class 12 Physics, Chemistry, Biology, English, Mathematics
  (OCR) and Computer Science (OCR);
  IGCSE Physics, Chemistry, Biology, Computer Science and
  Mathematics (Core only); O Level Physics, Chemistry, Biology and
  Computer Science; A Level Physics, Chemistry, Biology, Computer
  Science and Mathematics now draw their bank questions from the
  actual downloaded textbooks (954 MCQs, 955 short, 296 long;
  every MCQ answer verified against the book text). Two old-edition
  banks shipped in 2.1.0 were **removed** in 2.2.0 — Class 9
  Chemistry (old 2006 Caravan edition) and Class 9 Mathematics
  (old General Group / General Maths edition) — and the A Level
  Physics bank was **replaced** in 2.3.0 (old 2nd edition, 2014,
  swapped for the 3rd edition, 2020), because only new-syllabus
  books may be used. Class 9 Chemistry returned in 2.3.1 with a
  bank built from the new-SNC book by OCR, Class 10 Physics,
  Biology and English joined in 2.3.2, also built by OCR, and
  Class 10 Mathematics, Class 10 Pakistan Studies and Class 11
  Physics joined in 2.3.3, also built by OCR, and Class 11 Biology,
  Mathematics and Computer Science joined in 2.3.4, also built by
  OCR, and Class 12 Mathematics and Computer Science joined in
  2.5.0, also built by OCR. (Class 10 Pakistan
  Studies is the one exception to the new-SNC label: its edition
  cannot be verified from the book itself — see the table below.)
  See **Book-based banks** below for exactly which subjects are
  book-based — and which are not.
- **Effectively unlimited question bank.** Curated banks are combined
  with procedural generators — fresh-number Mathematics / Statistics
  problems (equations, percentages, mean, geometry, calculus) and
  definition-bank questions for the other subjects — so any count is
  filled in full: 25 short + 8 long, 100 MCQs, and beyond.
- **Real Maths questions.** Problems to solve with numbers, not
  definition recall.
- **Paper presets.** Mixed, Only MCQs (25), Only Short (25) and
  Only Long (8) — one tap; totals and sections adjust automatically
  and empty sections never appear.
- **Questions only.** Papers never leave answer space. The answer
  key is generated separately (MCQ answers; short/long questions are
  marked by teacher evaluation).
- **Chapter-wise or full syllabus**, per level and subject.
- **Books folder + Admin Panel (new in 2.4.0).** One `books/`
  folder holds all the books — PCTB under `books/pctb/class-9` …
  `class-12`, Cambridge under `books/cambridge/igcse|o-level|
  a-level`, hand-added books under `books/manual/` — with a shipped
  catalog (`books/books_catalog.json`, 124 downloaded book files)
  giving every book's exact path in the folder. The **Admin Panel**
  at `/admin` lists every book with Present / Not in folder status,
  imports every PDF from a local folder in one step, and offers
  **Add a book manually**: register a book (details + optional PDF
  upload) and type or bulk-paste its MCQs / short / long questions —
  manual questions are stored in `books/custom_questions.json` and
  merged into paper generation automatically. The book PDFs
  themselves are several GB, so they are not bundled in this ZIP;
  fill the folder once and the app never needs Google again (the
  banks built from the books ship inside the package either way).
  See `docs/ADMIN_PANEL.md` and `docs/BOOKS.md`.
- **Save / load / delete** generated papers in a local library.
- **Print-ready output** in the browser, plus plain-text downloads
  of the paper and the key.

## Book-based banks — what is actually from a textbook

Since 2.5.0, the banks for **37 subjects** in
`src/punjab_test_studio/data/level_bank.json` are built **only from
downloaded textbooks in new-syllabus editions** — not from the old
generic bank, and never from an old edition. Every MCQ answer was
verified against the book text before it was written.
Totals: **954 MCQs, 955 short, 296 long questions.**

| Level / Subject | Source book | MCQ | Short | Long |
| --- | --- | ---: | ---: | ---: |
| Class 9 Physics | PCTB Physics for Class 9 (English medium) | 25 | 25 | 8 |
| Class 9 English | PCTB English for Class 9 (NCP-2023) | 25 | 25 | 8 |
| Class 9 Computer Science | PCTB Computer Science for Class 9 (English medium) | 25 | 25 | 8 |
| Class 9 Biology *(new in 2.2.0)* | PCTB Biology, new SNC 2023 (2025-26, 11 chapters) — built by OCR of the scanned book | 25 | 25 | 8 |
| Class 9 Chemistry *(new in 2.3.1)* | PCTB Chemistry 9 (English medium), new SNC 2023 (13 chapters) — built by OCR of the scanned book (192 pages, 52,482 words) | 25 | 25 | 8 |
| Class 10 Physics *(new in 2.3.2)* | PCTB Physics 10 (English medium), new SNC 2023 (12 chapters) — built by OCR of the scanned book (204 pages, 59,599 words) | 25 | 25 | 8 |
| Class 10 Biology *(new in 2.3.2)* | PCTB Biology 10 (English medium), new SNC 2023 (10 chapters) — built by OCR of the scanned book (128 pages, 32,961 words) | 25 | 25 | 8 |
| Class 10 English *(new in 2.3.2)* | PCTB English 10, new SNC 2023 (10 chapters) — built by OCR of the scanned book (124 pages, 35,722 words) | 25 | 25 | 8 |
| Class 10 Chemistry *(new in 2.2.0)* | Chemistry 10, PECTAA 2026-27 (National Curriculum 2023) | 25 | 25 | 8 |
| Class 10 Mathematics *(new in 2.3.3)* | PCTB Mathematics 10 (English medium), new SNC 2023 (12 chapters) — built by OCR of the scanned book (248 pages, 60,927 words); MCQs taken from the end-of-unit Review Exercises and cross-checked against the book's own answer key, short/long are verbatim exercise problems with equations re-typeset as plain text (x^2, sqrt) | 25 | 25 | 8 |
| Class 10 Pakistan Studies *(new in 2.3.3)* | PCTB Pakistan Studies 10 (English medium), PECTAA (8 chapters) — built by OCR of the scanned book (57,134 words); **edition not verifiable from the book itself** (no curriculum/year line on p2) — the text cites Pakistan Economic Survey 2024-25 and Operation Bunyan-um-Marsoos (2025), consistent with a 2025/2026 PECTAA edition | 25 | 25 | 8 |
| Class 11 Physics *(new in 2.3.3)* | PCTB Physics 11 (English medium), new SNC 2023 (12 chapters) — built by OCR of the scanned book (96,426 words); figure-dependent MCQs (micrometer / Vernier readings) excluded | 25 | 25 | 8 |
| Class 11 Biology *(new in 2.3.4)* | PCTB Biology 11 (English medium), new SNC 2023 (12 chapters) — built by OCR of the scanned book (282 pages, 85,409 words); chapter-end SECTION 1/2/3 exercises recovered; two ambiguous MCQs excluded at build time | 25 | 25 | 8 |
| Class 11 Mathematics *(new in 2.3.4)* | PCTB Mathematics 11 (English medium), new SNC 2023 (14 chapters) — built by OCR of the scanned book (312 pages, 76,282 words); this book has NO multiple-choice sections, so its 25 MCQs were formed from the book's own exercise problems with answers computed and verified by hand | 25 | 25 | 8 |
| Class 11 Computer Science *(new in 2.3.4)* | PCTB Computer Science and Entrepreneurship 11 (English medium), new SNC 2023 (9 chapters) — built by OCR of the scanned book (144 pages, 41,906 words); Q1/Q2/Q3 chapter exercises recovered | 25 | 25 | 8 |
| Class 11 Chemistry *(new in 2.2.0)* | Chemistry 11, PECTAA SNC 2025 (National Curriculum 2023) | 25 | 25 | 8 |
| Class 11 English *(new in 2.2.0)* | English 11, PECTAA SNC 2025 | 25 | 25 | 8 |
| Class 12 Physics *(new in 2.2.0)* | Physics 12, PECTAA new textbook 2026-27 | 25 | 25 | 8 |
| Class 12 Chemistry *(new in 2.2.0)* | Chemistry 12, PECTAA new textbook 2026-27 | 25 | 25 | 8 |
| Class 12 Biology *(new in 2.2.0)* | Biology 12, PECTAA new textbook 2026-27 (Ch. 13–25) | 25 | 25 | 8 |
| Class 12 English *(new in 2.2.0)* | English 12, PECTAA new textbook 2026-27 | 25 | 25 | 8 |
| Class 12 Mathematics *(new in 2.5.0)* | PCTB Mathematics 12 (English medium), new SNC 2023 (11 chapters) — built by OCR of the scanned book (320 pages, 82,877 words); this book has NO chapter multiple-choice sections, so 10 MCQs are verbatim from the book's Model Paper (pp. 317–320) and 15 were formed from model-paper short problems with answers computed and verified by hand | 25 | 25 | 8 |
| Class 12 Computer Science *(new in 2.5.0)* | PCTB Computer Science and Entrepreneurship 12 (English medium), new SNC 2023, PECTAA July 2026 1st Experimental Edition (9 chapters) — built by OCR of the scanned book (147 pages, 64,458 words); 15 model-paper MCQs plus 10 chapter-exercise MCQs, short/long from the model paper | 25 | 25 | 8 |
| IGCSE Physics | Cambridge IGCSE Physics, 3rd ed. (Duncan & Kennett) + Teacher's Resource | 30 | 30 | 8 |
| IGCSE Chemistry | Cambridge IGCSE Chemistry, 3rd ed. + Complete Chemistry + Revision Guide + Teacher's Resource | 30 | 30 | 8 |
| IGCSE Biology | Cambridge IGCSE Biology, Hodder 3rd ed. (Mackean & Hayward) | 30 | 30 | 8 |
| IGCSE Computer Science *(new in 2.2.0)* | Cambridge IGCSE and O Level Computer Science, 2nd ed. (Watson & Williams, Hodder 2021; syllabuses 0478/0984/2210 from 2023) | 25 | 25 | 8 |
| IGCSE Mathematics *(new in 2.3.0, Core only)* | Cambridge IGCSE Core Mathematics, 5th ed. (Pimentel, Pimentel & Wall, Hodder 2023; syllabuses 0580/0980 from 2025) — Core level only; Extended-only topics (e.g. sine rule) are NOT in it | 25 | 25 | 8 |
| O Level Physics *(new in 2.2.0)* | Cambridge O Level Physics (Kennett & Duncan, Hodder 2021; syllabus 5054 from 2023) | 25 | 25 | 8 |
| O Level Chemistry *(new in 2.2.0)* | Cambridge O Level Chemistry (Bryan Earl & Wilford, Hodder 2021; syllabus 5070 from 2023) | 25 | 25 | 8 |
| O Level Biology *(new in 2.2.0)* | Cambridge O Level Biology (Mackean & Hayward, Hodder 2021; syllabus 5090 from 2023) | 25 | 25 | 8 |
| O Level Computer Science *(new in 2.2.0)* | Cambridge IGCSE and O Level Computer Science, 2nd ed. (Watson & Williams, Hodder 2021) — a separate question set from the IGCSE bank (0 shared questions) | 25 | 25 | 8 |
| A Level Physics *(replaced in 2.3.0)* | Cambridge International AS & A Level Physics Student's Book, 3rd ed. (Crundell & Goodwin, Hodder 2020; syllabus 9702 from 2022) — replaces the old 2nd-ed. coursebook bank | 25 | 25 | 8 |
| A Level Chemistry | Cambridge AS & A Level Chemistry Revision Guide (Bevan) | 29 | 30 | 8 |
| A Level Biology | Cambridge AS & A Level Biology Coursebook, 4th ed. | 35 | 35 | 8 |
| A Level Computer Science *(new in 2.2.0)* | Cambridge International AS & A Level Computer Science Coursebook, 2nd ed. (Langfield & Duddell, CUP 2019; syllabus 9618 from 2021) | 25 | 25 | 8 |
| A Level Mathematics *(new in 2.3.0)* | Cambridge International AS & A Level Mathematics Coursebooks (CUP 2018; syllabus 9709 from 2020): Pure Mathematics 1, Pure Mathematics 2 & 3, Mechanics, Probability & Statistics 1 | 25 | 25 | 8 |

A standard paper (25 MCQs + 25 short + 8 long) for any of these 37
subjects is drawn **entirely** from its book bank. If you request
more questions than the bank holds, the engine still tops the paper
up with its procedural generators (the unlimited fresh-number Maths
generators are unchanged) — so an oversized paper mixes book and
generated questions.

### Removed in 2.2.0 — old-edition banks (new-syllabus-only rule)

- **Class 9 Chemistry — book bank REMOVED, not kept.** The 2.1.0
  bank was built from the old Caravan edition approved under the
  National Curriculum **2006** (title page: NOC F.2-2/2010-Chem.).
  The new-SNC Chemistry book (13 chapters) exists only as a scanned
  PDF with no usable text, so no new-syllabus replacement could be
  built yet. Class 9 Chemistry papers are generated in full again,
  but from the generic bank — do not treat them as book-based.
  **Restored in 2.3.1:** a bank built from the new-SNC book by OCR
  (192 pages, 52,482 words) now covers Class 9 Chemistry — see the
  table above.
- **Class 9 Mathematics — book bank REMOVED, labelled generic.**
  Re-checked for 2.2.0: the 2.1.0 bank came from *PCTB General
  Mathematics* — the old General Group (Arts) edition — which was
  used because the new-SNC Science Mathematics text was too thin.
  General Maths is a different, pre-SNC book, so it fails the
  new-syllabus-only rule. The generic Class 9 Mathematics bank is
  restored, and the unlimited fresh-number Maths generators are
  unchanged.

### Replaced in 2.3.0 — A Level Physics (new-syllabus-only rule)

- **A Level Physics — old bank REPLACED, not kept.** The 2.1.0 /
  2.2.0 bank (30 MCQs) was built from the old Cambridge
  International AS & A Level Physics Coursebook, **2nd edition
  (Sang et al., CUP 2014)**, approved under the pre-2022 syllabus
  9702. It is replaced by a bank built from the Cambridge
  International AS & A Level Physics Student's Book, **3rd edition
  (Crundell & Goodwin, Hodder 2020; syllabus 9702 for first
  examination in 2022)** — same syllabus, current edition. The old
  2nd-edition bank is kept only as a labelled rollback copy in
  `backups/alevel-physics-2nd-ed-2014-v2.2.0.json`. Papers now draw
  25/25/8 from the 3rd-edition bank; 0 questions come from the old
  2nd-edition bank (5 generic wordings, e.g. unit questions, happen
  to be worded identically in both books).

### NOT book-based — these keep the previous generic banks

Do not treat the following as covered by a textbook. Their papers
are still generated in full, but from the previous generic /
procedural banks:

- **Class 9 Mathematics** — book bank removed in 2.2.0 (see above);
  generic bank. (Class 9 Chemistry is book-based again since
  2.3.1 — new-SNC bank built by OCR; see the table above.)
- **Class 9 Urdu, Islamiat (Akhlaqiat), Pakistan Studies /
  Tarjuma Tul Quran, and the Urdu-medium sciences** — no book-based
  bank. The new-syllabus books were found but are **scanned-only**
  (0 usable sentences in every copy); OCR is the only route.
- **Class 10 — all subjects except Physics, Biology, English,
  Chemistry, Mathematics and Pakistan Studies.** Urdu and Islamiat
  books were downloaded but are **scanned-only**; Computer Science
  has a watermark-only text layer (0 usable words). OCR is the
  only route.
- **Class 11 — all subjects except Physics, Biology, Mathematics,
  Computer Science, Chemistry and English.**
  Urdu, Islamiat and Statistics books are **scanned-only**.
  **Class 11 Pakistan Studies does not exist** as a separate PCTB book (Pakistan Studies
  is a Class 12 compulsory subject in Punjab BISE).
- **Class 12 — all subjects except Physics, Chemistry, Biology,
  English, Mathematics and Computer Science.** Urdu, Pakistan
  Studies and Statistics books are **scanned-only** (the Pakistan
  Studies book is Urdu-only and its OCR came out garbled; the
  Statistics book that was found is an old edition and was
  rejected). **Class 12 Islamiat
  (compulsory) does not exist** as a separate PCTB book (compulsory
  Islamiat is a Class 11 subject); no new-syllabus PCTB textbook for
  Class 12 Islamiat Elective was found either.
- **ICS Part 1 and Part 2 — all subjects.** No books were available.
- **IGCSE English and A Level English** — **not found** as a
  downloadable new-syllabus book after searching several sources
  (only samples, frontmatter or shop listings); generic banks
  remain. Old editions found on the way (e.g. A Level English
  1st ed. 2014) were rejected — no bank was built from them.
  IGCSE and A Level **Mathematics were found in 2.3.0** (see the
  table above). **O Level Mathematics (4024, 3rd ed. 2023) and O
  Level English Language (1123, 3rd ed. 2022)** — also not found
  free anywhere; generic banks remain.
- **A Level Chemistry Coursebook, 3rd ed. (CUP 2020)** — not found
  free anywhere (archive.org has only the 2011/2014 editions;
  other links are login-only or password-gated file lockers);
  generic bank remains.
- **Scanned-blank Cambridge books from the first round** — still no
  readable new-syllabus copy, so their content is in **no** bank:
  A Level Physics Revision Guide, A Level Physics Book and A Level
  Chemistry (Peter Cann). (The A Level Biology Revision Guide now
  has a readable 3rd-edition copy, but A Level Biology is already
  covered by its coursebook bank, so no duplicate bank was made.)

### Notes

- **Restart after editing a bank.** The JSON banks are loaded once,
  at import time — restart the app (`python run.py`) to pick up any
  change to `level_bank.json`.
- **Questions are not chapter-tagged.** A book question enters the
  whole subject pool for its level and can appear in any chapter's
  paper; a chapter name in `syllabus.json` only makes it selectable.
- **The textbook PDFs are not bundled** with this project — only the
  question banks built from them are — so the app works fully
  offline and never needs to fetch a book again.
- **Rollback:** eight backups ship in `backups/` —
  `level_bank-generic-pre-book-merge.json` (the generic bank as
  shipped in 2.0.0), `level_bank-v2.1.0-pre-missing-merge.json`
  (the bank exactly as shipped in 2.1.0, before the 2.2.0 merge and
  removals), `level_bank-v2.2.0-pre-round3-merge.json` (the bank
  exactly as shipped in 2.2.0, before the 2.3.0 merge and the
  A Level Physics swap),
  `level_bank-v2.3.0-pre-chem231-merge.json` (the bank exactly as
  shipped in 2.3.0, before the 2.3.1 Class 9 Chemistry merge),
  `level_bank-v2.3.1-pre-class10-232-merge.json` (the bank exactly
  as shipped in 2.3.1, before the 2.3.2 Class 10 merge),
  `level_bank-v2.3.2-pre-233-merge.json` (the bank exactly as
  shipped in 2.3.2, before the 2.3.3 Class 10 Mathematics /
  Pakistan Studies and Class 11 Physics merge),
  `level_bank-v2.3.3-pre-234-merge.json` (the bank exactly as
  shipped in 2.3.3, before the 2.3.4 Class 11 Biology /
  Mathematics and Computer Science merge) and
  `alevel-physics-2nd-ed-2014-v2.2.0.json` (the removed old
  2nd-edition A Level Physics bank on its own). To restore a full
  bank, copy it over `src/punjab_test_studio/data/level_bank.json`
  and restart.

## Quick start

### Web app

```bash
pip install -r requirements.txt
python run.py            # http://127.0.0.1:5000
```

### As a package

```bash
pip install -e .
pts-web                  # web app
pts --cli                # terminal interface
pts                      # desktop GUI (falls back to CLI headless)
```

### In Python / Jupyter

```python
from punjab_test_studio import generate_paper, paper_text

paper = generate_paper("9", "Mathematics",
                       mcq_count=25, short_count=0, long_count=0)
print(paper_text(paper))   # an only-MCQs paper
```

See `notebooks/punjab-test-studio.ipynb` for a guided tour.

### Docker

```bash
docker compose up --build   # http://127.0.0.1:5000
```

## Project structure

```
punjab-test-studio/
├── run.py                  # local web entry point
├── wsgi.py                 # production WSGI entry point
├── pyproject.toml          # packaging, console scripts, pytest
├── requirements.txt        # runtime dependency (Flask)
├── requirements-dev.txt    # + pytest
├── Dockerfile / docker-compose.yml
├── Makefile                # install / test / web / cli / check-bank
├── books/                  # THE books folder: catalog + pctb/ +
│                           # cambridge/ + manual/ (see books/README.md)
├── docs/                   # ARCHITECTURE, API, DEPLOYMENT, DEVELOPMENT,
│                           # ADMIN_PANEL, BOOKS
├── notebooks/              # guided Jupyter tour of the package
├── scripts/
│   ├── check_bank.py       # audits every level+subject bank fill
│   └── import_books.py     # copy book PDFs into books/ from a folder
├── backups/
│   ├── level_bank-generic-pre-book-merge.json
│   │                       # generic bank as shipped in 2.0.0 (rollback)
│   ├── level_bank-v2.1.0-pre-missing-merge.json
│   │                       # bank as shipped in 2.1.0 (rollback)
│   ├── level_bank-v2.2.0-pre-round3-merge.json
│   │                       # bank as shipped in 2.2.0 (rollback)
│   ├── level_bank-v2.3.0-pre-chem231-merge.json
│   │                       # bank as shipped in 2.3.0 (rollback)
│   └── alevel-physics-2nd-ed-2014-v2.2.0.json
│                           # removed old A Level Physics bank (rollback)
├── src/punjab_test_studio/
│   ├── __init__.py         # public API: generate_paper, paper_text, key_text
│   ├── __main__.py         # GUI / CLI entry point
│   ├── config.py           # environment-driven configuration
│   ├── core/               # the domain: no web, no UI
│   │   ├── catalog.py      #   levels, boards, subjects, chapters
│   │   ├── constants.py    #   level labels, boards, presets
│   │   ├── books.py        #   books folder, catalog, manual books/questions
│   │   ├── data.py         #   JSON bank loaders
│   │   ├── generators.py   #   bank lookups + procedural generators
│   │   ├── engine.py       #   fill_pool + generate_paper
│   │   ├── rendering.py    #   paper_text / key_text (questions only)
│   │   ├── storage.py      #   saved-tests library (JSON file)
│   │   └── helpers.py
│   ├── data/               # syllabus + question banks + books catalog (JSON)
│   ├── interfaces/         # cli.py · gui.py (Tkinter) · notebook.py
│   └── web/                # Flask app factory, routes, JSON API,
│                           # templates/ and static/ (css, js, img)
└── tests/                  # pytest: catalog, generators, engine,
                            # storage, API and web flows
```

## Configuration

All settings come from the environment — see `.env.example`:
`FLASK_ENV`, `SECRET_KEY`, `HOST`, `PORT`, `PTS_DATA_DIR`,
`PTS_SAVED_TESTS_FILE`, `PTS_BOOKS_DIR`, `PTS_ADMIN_PASSWORD`.

## Development

```bash
make dev        # install dev dependencies + the package (editable)
make test       # run the test suite (43 tests)
make check-bank # verify all 68 level/subject banks fill 25+25+8
```

Further reading: `docs/ARCHITECTURE.md`, `docs/API.md`,
`docs/DEPLOYMENT.md`, `docs/DEVELOPMENT.md`, `docs/ADMIN_PANEL.md`,
`docs/BOOKS.md`.

## License

MIT — see `LICENSE`.
# Itonix Solutions edition

Start with `START_HERE.txt` for the updated account setup, private library, watermarked PDF export, and deployment limitations. Older documentation below describes the earlier edition.


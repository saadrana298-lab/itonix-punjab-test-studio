# Changelog

## Itonix release follow-up — 2026-12-03

- Revocable server sessions prevent replay of signed-out cookies.
- Eight-hour expiry is enforced on the server; sign-in rotates the session.
- The paper-builder script no longer runs on admin pages.
- Updated admin documentation and expanded security coverage to 72 passing tests.

Historical entries below describe the earlier access model and feature set.

## 2.5.0 — 2026-11-23

Two more subjects become book-based, both built from their PCTB
books by OCR — the last English-medium PCTB books from the
round-3 OCR batch.

- **Class 12 Mathematics — new book bank (25 MCQs / 25 short /
  8 long).** PCTB Mathematics 12 (English medium), new SNC
  (Updated/Revised National Curriculum of Pakistan 2023,
  PECTAA), 11 chapters — built by OCR of the scanned book
  (320 pages, 82,877 words). This book has **no chapter
  multiple-choice sections**, so 10 MCQs are verbatim from the
  book's Model Paper (pp. 317–320) and 15 were formed from
  model-paper short problems with answers computed and
  verified by hand; short/long are the book's own problems.
- **Class 12 Computer Science — new book bank (25 MCQs /
  25 short / 8 long).** PCTB Computer Science and
  Entrepreneurship 12 (English medium), new SNC (Revised
  National Curriculum of Pakistan 2023, PECTAA, July 2026
  1st Experimental Edition), 9 chapters — built by OCR of the
  scanned book (147 pages, 64,458 words). 15 model-paper MCQs
  plus 10 chapter-exercise MCQs; short/long from the model
  paper (27 shorts + 5 longs) and chapter exercises.
- Both banks passed `verify_bank.py` before merging
  (25/25/8, 4 distinct options, answer among the options,
  **0 unverified answers**). No per-question independent
  hand-check beyond the MCQ answers — same caveat as
  v2.3.0–v2.3.4.
- **Not added, deliberately:** the 5 Cambridge OCR books (all
  rejected as old editions), Class 11/12 Statistics (rejected
  old editions), Class 12 Pakistan Studies (Urdu-only book,
  garbled OCR) and every Urdu-script book — the
  new-syllabus-only rule is unchanged.
- Book-based coverage is now **37 subjects** (954 MCQs,
  955 short, 296 long). Class 12 now has six book-based
  subjects; only Urdu, Pakistan Studies, Statistics and
  Islamiat remain generic there.
- Everything from 2.4.0 is unchanged: the `books/` folder,
  the Admin Panel (`/admin`) with manual book/question adds,
  the unlimited fresh-number Maths generators, the
  Mixed / Only-MCQ / Only-Short / Only-Long presets, and
  questions-only papers with a separate answer key.
- Tests: 43 passing (unchanged suite). The pre-merge bank is
  kept in `backups/level_bank-v2.4.0-pre-250-merge.json`.

## 2.4.0 — 2026-11-23

Books folder + Admin Panel, as requested: one folder for all the
books, an option to add books manually, and all of it on an admin
panel.

- **New `books/` folder** at the project root holding all the
  books: `pctb/class-9` … `pctb/class-12`, `cambridge/igcse`,
  `cambridge/o-level`, `cambridge/a-level`, and `manual/` for
  hand-added books. It ships with `books/README.md` and
  `books_catalog.json` — a catalog of **124 downloaded book files**
  (every PCTB and Cambridge PDF collected for this project,
  including the source-variant copies and the copies rejected as
  old editions, marked as such), each with the exact path its PDF
  belongs at inside `books/` and its size. The PDFs themselves are
  several GB in total and are **not** bundled in the ZIP; fill the
  folder once (Admin import, `scripts/import_books.py`, or by
  copying files to their catalog paths) and the app never needs
  Google again. The question banks built from the books ship inside
  the package as before, so tests work offline either way.
- **New Admin Panel** at `/admin` (linked from the site header):
  a dashboard (books folder location, catalog count, files
  present, manual books/questions counts, one-step *Import all
  books from a local folder*), a **Books** page (every catalog +
  manual book, level filter and search, Present / Not in folder
  status, download for present files, delete for manual books, and
  the *Add a book manually* form), and a **Manual questions** page
  (add one MCQ / short / long question at a time, or bulk-paste
  many; delete individually).
- **Manually added books and questions are real, not just a list.**
  Books registered by hand are stored in `books/custom_books.json`
  (uploaded PDFs in `books/manual/`); questions typed in for a
  level + subject are stored in `books/custom_questions.json` and
  merged by `get_questions` ahead of the built-in bank, so
  generated papers use them automatically.
- **New JSON API** under `/api/v1/admin/`: `summary`, `books`
  (GET/POST), `books/upload`, `books/import`, `books/<id>`
  (DELETE), `questions` (GET/POST/DELETE).
- **Optional password:** set `PTS_ADMIN_PASSWORD` and the panel
  asks for a login (API: same session or `X-Admin-Password`
  header). Unset, the panel is open — local use only.
- New core module `core/books.py`; new docs `docs/ADMIN_PANEL.md`
  and `docs/BOOKS.md` (the latter was already referenced by the
  built-in book entries). Books folder location:
  `$PTS_BOOKS_DIR`, else `$PTS_DATA_DIR/books`, else the project's
  `books/`.
- Tests: 43 passing (38 previous + 5 new Admin Panel tests:
  dashboard/books pages, API summary + catalog, manual book
  add/upload/delete, manual questions flowing into a generated
  paper, and folder import). `level_bank.json` is unchanged in
  this release — all 35 book-based subjects and the generic
  fallback behave exactly as in 2.3.4.

## 2.3.4 — 2026-11-23

Three more subjects become book-based, all built from their PCTB
books by OCR.

- Added 3 `level|subject` banks to `level_bank.json`, each 25 MCQs /
  25 short / 8 long: **Class 11 Biology** — PCTB Biology 11
  (English medium), new SNC 2023 (12 chapters), OCR of the
  scanned PDF (282 pages, 85,409 words); chapter-end SECTION 1/2/3
  exercises recovered. **Class 11 Mathematics** — PCTB Mathematics
  11 (English medium), new SNC 2023 (14 chapters), OCR (312 pages,
  76,282 words); this book has NO multiple-choice sections, so its
  25 MCQs were formed from the book's own exercise problems with
  answers computed and verified by hand (not from the garbled
  answers section pp. 294-312); short/long are verbatim exercise
  problems. **Class 11 Computer Science** — PCTB Computer Science
  and Entrepreneurship 11 (English medium), new SNC 2023
  (9 chapters), OCR (144 pages, 41,906 words); Q1/Q2/Q3 chapter
  exercises recovered.
- Grounding: every MCQ answer was verified against the OCR text
  before it was written (machine check: 25/25 for all three banks,
  0 unverified — stronger than 2.3.3, where 5 answers were
  machine-flagged and hand-confirmed). All 25 Biology MCQs were
  verified against known biology (Archaea ether-linked lipids,
  peptidoglycan in Bacteria only, reverse transcriptase, lysosomes
  bud from the Golgi apparatus, xylem does not transport food),
  all 25 Mathematics MCQs by computation (cos(-1230 deg) =
  -sqrt(3)/2, derangement D4 = 9, lim sin 7x/x = 7, room length
  15 m, direction cosines sum to 1), and all 25 Computer Science
  MCQs against known facts (Scrum sprints, complexity class P,
  bubble sort, append(), hybrid cloud, PaaS). Short/long grounding
  was machine-checked (first-8 short + all-8 long >= 50% of
  content words present in the OCR text, per bank: Biology 1.00 /
  1.00, Mathematics min 0.71 short / 0.80 long, Computer Science
  1.00 / 1.00). No per-question independent hand-check beyond the
  MCQ answers — the same caveat as 2.3.0-2.3.3. One near-ambiguous
  item, kept: CS Q3 ("short cycles or sprints") — Agile also uses
  sprints, but Scrum is the sprint framework and the intended book
  answer. Two ambiguous Biology MCQs and one ambiguous CS MCQ were
  excluded at build time (see the OCR banks README).
- Book-based coverage is now **35 subjects** (904 MCQs, 905 short,
  280 long).
- Class 11 Biology, Class 11 Mathematics and Class 11 Computer
  Science **replaced** their generic entries in `level_bank.json`
  (all three were equal to the generic backup). All three papers
  now draw 25/25/8 entirely from their new book banks, with 0
  questions from the shared generic banks. An oversized 60/40/12
  request for Class 11 Mathematics still fills via the procedural
  fresh-number generators.
- Class 11 now has only Urdu, Islamiat and Statistics left
  generic.
- Backups: `backups/level_bank-v2.3.3-pre-234-merge.json` holds
  the bank exactly as shipped in 2.3.3; the 2.0.0 generic, 2.1.0,
  2.2.0, 2.3.0, 2.3.1, 2.3.2 and old A Level Physics 2nd-edition
  backups are kept alongside it.
- Unchanged: unlimited Maths/Statistics generators, Mixed / Only
  MCQs / Only Short / Only Long presets, questions-only papers with
  a separate answer key. Banks load at import time — restart the
  app after editing the JSON banks.

## 2.3.3 — 2026-11-23

Three more subjects become book-based, all built from their PCTB
books by OCR.

- Added 3 `level|subject` banks to `level_bank.json`, each 25 MCQs /
  25 short / 8 long: **Class 10 Mathematics** — PCTB Mathematics
  10 (English medium), new SNC 2023 (12 chapters), OCR of the
  scanned PDF (248 pages, 60,927 words); MCQs taken from the
  end-of-unit Review Exercises and cross-checked against the book's
  own answer key (OCR pp. 214-238), short/long are verbatim
  exercise problems with equations re-typeset as plain text
  (x^2, sqrt). **Class 10 Pakistan Studies** — PCTB Pakistan
  Studies 10 (English medium), PECTAA (8 chapters), OCR
  (57,134 words). **Class 11 Physics** — PCTB Physics 11
  (English medium), new SNC 2023 (12 chapters), OCR (96,426
  words); figure-dependent MCQs (micrometer / Vernier readings)
  were excluded.
- Grounding: every MCQ answer was verified against the OCR text
  before it was written (machine check: 23/25 Maths, 24/25 Pak
  Studies, 23/25 11-Physics; the 5 flagged answers were all
  hand-confirmed grounded — the misses were OCR noise only, e.g.
  theta rendered as 6/8/@, "Seventeendays", "bettermentof
  mankind"). All 25 Maths MCQs were verified by computation,
  all 25 11-Physics MCQs by physics/computation (incl. the 1 kg /
  1 J height 0.102 m, the swing speed 4.4 m/s, the force x4 when
  the distance is halved), and all 25 Pak Studies MCQs against
  known facts (Congress Ministries 1937-39, LFO seats 313, the
  1965 war's 17 days, NDMA 2007, SAARC 1985, hockey World Cup x4).
  Short/long grounding was machine-checked (first-8 short + all-8
  long >= 50% of content words present in the OCR text, per bank).
  No per-question independent hand-check beyond the MCQ answers —
  the same caveat as 2.3.0-2.3.2.
- **Caveat — Class 10 Pakistan Studies edition:** the edition
  cannot be verified from the book itself (no curriculum/year line
  on p2). The text cites Pakistan Economic Survey 2024-25 and
  Operation Bunyan-um-Marsoos (2025), consistent with a 2025/2026
  PECTAA edition; the bank's source field flags this, and the
  README does not claim a verified new-SNC edition for this one.
- Book-based coverage is now **32 subjects** (829 MCQs, 830 short,
  256 long).
- Class 10 Mathematics and Class 11 Physics **replaced** their
  generic entries in `level_bank.json` (both were equal to the
  generic backup); Class 10 Pakistan Studies was a pure add. All
  three papers now draw 25/25/8 entirely from their new book
  banks, with 0 questions from the shared generic banks. An
  oversized 60/40/12 request for Class 10 Mathematics still fills
  via the procedural fresh-number generators.
- Class 10 now has only Urdu, Islamiat and Computer Science left
  generic; Class 11 only Biology, Mathematics, Urdu, Islamiat,
  Computer Science and Statistics.
- Backups: `backups/level_bank-v2.3.2-pre-233-merge.json` holds
  the bank exactly as shipped in 2.3.2; the 2.0.0 generic, 2.1.0,
  2.2.0, 2.3.0, 2.3.1 and old A Level Physics 2nd-edition backups
  are kept alongside it.
- Unchanged: unlimited Maths/Statistics generators, Mixed / Only
  MCQs / Only Short / Only Long presets, questions-only papers with
  a separate answer key. Banks load at import time — restart the
  app after editing the JSON banks.

## 2.3.2 — 2026-11-23

Three more Class 10 subjects become book-based, all built from
their new-SNC books by OCR.

- Added 3 `level|subject` banks to `level_bank.json`, each 25 MCQs /
  25 short / 8 long: **Class 10 Physics** — PCTB Physics 10
  (English medium), new SNC 2023 (12 chapters), OCR of the scanned
  PDF (204 pages, 59,599 words); **Class 10 Biology** — PCTB
  Biology 10 (English medium), new SNC 2023 (10 chapters), OCR
  (128 pages, 32,961 words); **Class 10 English** — PCTB English
  10, new SNC 2023 (10 chapters), OCR (124 pages, 35,722 words).
  Every MCQ answer was verified against the OCR text before it was
  written (all 25 answers per bank grounded; hand spot-checks on
  sampled questions — electrical breakdown, longitudinal waves,
  central dogma, cerebellum, the Swallow's migration to Egypt —
  all factually correct and tied to the textbook content).
- Book-based coverage is now **29 subjects** (754 MCQs, 755 short,
  232 long).
- Class 10 Physics, Biology and English papers now draw 25/25/8
  entirely from their new book banks, with 0 questions from the
  shared generic banks.
- Backups: `backups/level_bank-v2.3.1-pre-class10-232-merge.json`
  holds the bank exactly as shipped in 2.3.1; the 2.0.0 generic,
  2.1.0, 2.2.0, 2.3.0 and old A Level Physics 2nd-edition backups
  are kept alongside it.
- Unchanged: unlimited Maths/Statistics generators, Mixed / Only
  MCQs / Only Short / Only Long presets, questions-only papers with
  a separate answer key. Banks load at import time — restart the
  app after editing the JSON banks.

## 2.3.1 — 2026-11-23

Class 9 Chemistry returns as a book-based subject: the gap left
when its old 2006-edition bank was removed in 2.2.0 is closed by a
bank built from the new-SNC book by OCR.

- Added 1 `level|subject` bank to `level_bank.json`, 25 MCQs /
  25 short / 8 long: **Class 9 Chemistry** — PCTB Chemistry 9
  (English medium), new SNC (Updated/Revised National Curriculum
  of Pakistan 2023, 13 chapters), built by OCR of the scanned PDF
  (192/192 pages, 52,482 words). Every MCQ answer was verified
  against the OCR text before it was written (24/25 are literal
  substrings; the 25th, "Na2O" as the most basic oxide, is
  rendered "NaO" by the OCR with the subscript dropped and is
  factually correct); two numerical answers were re-checked by
  hand (25 g H2SO4 = 0.255 mol; Al in 204 g Al2O3 = 108 g).
- Book-based coverage is now **26 subjects** (679 MCQs, 680 short,
  208 long).
- Class 9 Chemistry papers now draw 25/25/8 entirely from the new
  book bank, with 0 questions from the shared generic Chemistry
  bank.
- Backups: `backups/level_bank-v2.3.0-pre-chem231-merge.json` holds
  the bank exactly as shipped in 2.3.0; the 2.0.0 generic, 2.1.0,
  2.2.0 and old A Level Physics 2nd-edition backups are kept
  alongside it.
- Unchanged: unlimited Maths/Statistics generators, Mixed / Only
  MCQs / Only Short / Only Long presets, questions-only papers with
  a separate answer key. Banks load at import time — restart the
  app after editing the JSON banks.

## 2.3.0 — 2026-11-23

Round-3 Cambridge banks merged: 2 new book-based subjects added,
and the A Level Physics bank replaced under the new-syllabus-only
rule.

- Added 2 `level|subject` banks to `level_bank.json`, each
  25 MCQs / 25 short / 8 long, built only from new-syllabus
  textbook editions with every MCQ answer verified against the
  book text (50 MCQs, 50 short, 16 long in total):
  IGCSE Mathematics (Cambridge IGCSE Core Mathematics, 5th ed.,
  Pimentel, Hodder 2023; syllabuses 0580/0980 from 2025 — **Core
  level only**; Extended-only topics such as the sine rule are
  NOT in it) and A Level Mathematics (Cambridge International AS
  & A Level Mathematics Coursebooks, CUP 2018; syllabus 9709 from
  2020: Pure Mathematics 1, Pure Mathematics 2 & 3, Mechanics,
  Probability & Statistics 1). Note: the round-3 banks store
  short/long questions as `[question, answer]` pairs; the merged
  bank stores the question text only, as the engine renders
  short/long questions without answers (the key lists MCQ
  answers only).
- **Replaced `alevel|Physics` (old 2nd edition removed, not
  kept).** Its 2.1.0/2.2.0 bank (30 MCQs) was built from the old
  Cambridge International AS & A Level Physics Coursebook, 2nd
  edition (Sang et al., CUP 2014, pre-2022 syllabus 9702). It is
  replaced by a bank built from the Cambridge International AS &
  A Level Physics Student's Book, 3rd edition (Crundell &
  Goodwin, Hodder 2020; syllabus 9702 for first examination in
  2022). The old bank is kept only as a labelled rollback copy:
  `backups/alevel-physics-2nd-ed-2014-v2.2.0.json`. Papers now
  draw 25/25/8 from the 3rd-edition bank, with 0 questions from
  the old 2nd-edition bank.
- Book-based coverage is now **25 subjects** (654 MCQs, 655 short,
  200 long).
- Still **not found / scanned-only** (generic banks remain, stated
  plainly in the README): Class 9 Chemistry (new SNC — OCR retry
  in progress), Urdu, Islamiat/Akhlaqiat, Tarjuma Tul Quran and
  Urdu-medium sciences (scanned); Class 10 all subjects except
  Chemistry (scanned); Class 11 all except Chemistry/English
  (scanned); Class 12 all except Physics/Chemistry/Biology/
  English (scanned); ICS Part 1/2 (no books); IGCSE and A Level
  English, O Level Mathematics (4024, 3rd ed. 2023) and O Level
  English Language (1123, 3rd ed. 2022) (no downloadable
  new-syllabus book found; old editions rejected); A Level
  Chemistry Coursebook 3rd ed. 2020 (not found free anywhere);
  A Level Physics Revision Guide / Physics Book / Chemistry
  (Peter Cann) (scanned-blank, no readable new copy).
- Backups: `backups/level_bank-v2.2.0-pre-round3-merge.json` holds
  the bank exactly as shipped in 2.2.0; the 2.0.0 generic and
  2.1.0 backups are kept alongside it.
- Unchanged: unlimited Maths/Statistics generators, Mixed / Only
  MCQs / Only Short / Only Long presets, questions-only papers with
  a separate answer key. Banks load at import time — restart the
  app after editing the JSON banks.

## 2.2.0 — 2026-11-23

Missing-books hunt merged: 14 new book-based banks added, and the
old-edition banks removed under the new-syllabus-only rule.

- Added 14 `level|subject` banks to `level_bank.json`, each
  25 MCQs / 25 short / 8 long, built only from new-syllabus textbook
  editions with every MCQ answer verified against the book text
  (350 MCQs, 350 short, 112 long in total):
  IGCSE Computer Science; O Level Physics, Chemistry, Biology and
  Computer Science; A Level Computer Science; Class 9 Biology
  (OCR of the scanned new-SNC 2023 book); Class 10 Chemistry;
  Class 11 Chemistry and English; Class 12 Physics, Chemistry,
  Biology and English.
- Book-based coverage is now **23 subjects** (609 MCQs, 605 short,
  184 long). O Level now has its own book banks — the direct entries
  take precedence over the old IGCSE → O Level aliases, which are
  unchanged.
- **Removed `9|Chemistry` (deleted, not kept).** Its 2.1.0 bank was
  built from the old Caravan edition approved under the National
  Curriculum 2006. The new-SNC replacement exists only as a scanned
  PDF, so Class 9 Chemistry falls back to the generic bank until
  the new book is OCR'd.
- **Removed `9|Mathematics` as book-based (reverted to generic).**
  Re-check: its 2.1.0 bank came from PCTB General Mathematics, the
  old General Group edition, substituted for the thin new-SNC
  Science Maths text — it fails the new-syllabus-only rule. The
  generic bank entry is restored; the unlimited fresh-number Maths
  generators are unchanged.
- Still **not found / scanned-only** (generic banks remain, stated
  plainly in the README): Class 9 Chemistry (new SNC), Urdu,
  Islamiat/Akhlaqiat, Tarjuma Tul Quran and Urdu-medium sciences
  (scanned); Class 10 all subjects except Chemistry (scanned);
  Class 11 all except Chemistry/English (scanned; Pakistan Studies
  has no separate Class 11 PCTB book); Class 12 all except
  Physics/Chemistry/Biology/English (scanned; compulsory Islamiat
  has no separate Class 12 PCTB book); ICS Part 1/2 (no books);
  IGCSE and A Level Mathematics and English (no downloadable
  new-syllabus book found; old editions rejected); A Level Physics
  Revision Guide / Physics Book / Chemistry (Peter Cann)
  (scanned-blank, no readable new copy).
- Backups: `backups/level_bank-v2.1.0-pre-missing-merge.json` holds
  the bank exactly as shipped in 2.1.0; the 2.0.0 generic backup is
  kept alongside it.
- Unchanged: unlimited Maths/Statistics generators, Mixed / Only
  MCQs / Only Short / Only Long presets, questions-only papers with
  a separate answer key. Banks load at import time — restart the
  app after editing the JSON banks.

## 2.1.0 — 2026-11-23

Book-based question banks merged into `level_bank.json`.

- Replaced/added 11 `level|subject` banks built only from the
  downloaded textbooks (309 MCQs, 305 short, 89 long; every MCQ
  answer verified against the book text): Class 9 Mathematics,
  Physics, Chemistry, English, Computer Science; IGCSE Physics,
  Chemistry, Biology; A Level Physics, Chemistry, Biology.
- The new direct IGCSE entries take precedence over the old
  IGCSE → O Level aliases in `bank_alias.json`; O Level banks are
  unchanged.
- Backup of the pre-merge generic bank:
  `backups/level_bank-generic-pre-book-merge.json`.
- README now labels exactly which subjects are book-based and which
  still use the generic/procedural banks (Class 9 Biology has 0
  book-based questions — its PDFs are scanned images; Class 10/11/12
  have no verifiable book text; 5 Cambridge books are scanned-blank).
- Unchanged: unlimited Maths/Statistics generators, Mixed / Only
  MCQs / Only Short / Only Long presets, questions-only papers with
  a separate answer key. Banks load at import time — restart the
  app after editing the JSON banks.

## 2.0.0 — 2026-11-21

Production restructure of the Punjab Test Studio into an installable
Python package. Same behaviour, professional layout:

- Split the single-file script into `src/punjab_test_studio/` with a
  framework-free `core` package (catalog, generators, engine,
  rendering, storage) and thin interfaces (web, CLI, GUI, notebook).
- Question banks moved out of code into versioned JSON data files
  (`syllabus`, `question_bank`, `level_bank`, `bank_alias`,
  `subject_defs`).
- New Flask web app (application factory, blueprints, templates,
  static assets) and a versioned JSON API at `/api/v1`.
- Packaging: `pyproject.toml`, console scripts (`pts`, `pts-web`),
  `requirements*.txt`, Dockerfile + docker-compose, Makefile.
- Test suite (pytest, 38 tests) and `scripts/check_bank.py` audit
  covering all 68 level/subject combinations.
- Documentation: README, architecture, API, deployment and
  development guides.

## 1.x — single-file releases

- HTML/JS edition, then a Python edition (GUI + CLI + Jupyter) with
  9 levels (Class 9–12, ICS Part 1–2, O Level, IGCSE, A Level),
  an effectively unlimited bank (fresh-number Maths/Statistics
  generators + definition banks), Mixed / Only MCQs / Only Short /
  Only Long presets, questions-only papers with a separate answer
  key, and save/load of generated tests.

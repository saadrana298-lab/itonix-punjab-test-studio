# ITONIX Test Studio — Textbook Edition Comparison & Verification Report

> **Audit Date:** 2026-12-07  
> **Drive Folder Inspected:** `https://drive.google.com/drive/folders/19dv241mY6lhMMCa6ARYEPdFe7C-SvgCv`  
> **Official Reference Source:** `https://pectaa.edu.pk/curriculum-compliance/`  
> **Policy:** No books were deleted or automatically approved. Admin human inspection of title/copyright pages is required before setting `Verified current edition` in `/admin/drive`.

---

## 1. Executive Summary

Comparing the Drive library (`Catalogue.csv`, **213** entries + `Failed_Downloads_Report.csv`, **5** failed entries) against the live official **PECTAA Curriculum & Compliance** portal (**332** e-book links plus **AY 2026-27 Smart Syllabus / ALP** notifications) reveals **significant edition drift and missing current textbooks across Classes 9–12**:

1. **Class 10 (Major Edition Drift):** The Drive `Class 10` folder contains older **2018/2020** and **2023-24** editions for core subjects (Physics, Chemistry, Biology, Mathematics, Computer Science, English, Urdu, Pakistan Studies), whereas PECTAA now publishes **new 2026-27 editions** (created September 2026).
2. **Class 11 (Completely Missing from Drive):** The Drive folder has **no `Class 11` folder** (`Failed_Downloads_Report.csv` records `Class 11 | (No links listed on source page)` from when the folder was originally archived). PECTAA now publishes **2025-26** and **2026** Grade 11 textbooks (English, Urdu, Islamiyat, Physics, Mathematics, Biology, Chemistry, Computer Science, etc.).
3. **Class 12 (New August 2026 Editions + Failed Physics Download):** Drive's `Class 12` folder has **2020** editions and **failed to download `Physics 2022`** (`status=failed`, 0 pages). PECTAA now publishes **27.08.2026** editions for Grade 12 English, Urdu, Pakistan Studies (EM/UM), Biology, Mathematics, Computer, and Physics.
4. **Class 09 (Partial Drift + Newly Added Urdu-Medium & 2026-27 Editions):** Drive has **2025-26** English-Medium Physics/Chemistry/Biology/Computer/Math, but PECTAA now links different/newer file IDs for **Physics 9 (EM/UM)**, **Biology 9 (UM) 03.09.26**, **Chemistry 9 (UM) 03.09.26**, and **Computer and Entrepreneur 9 (2026-27)**, while Drive's 2020 Math (Science Group) downloads failed.
5. **Why Filename/Upload-Date Inspection Alone Is Insufficient (PDF Evidence):** Direct inspection of 7 textbook PDFs via PyMuPDF showed that:
   - PECTAA's `Math 10 (EM)` link omits `(2026-27)` in its link text, yet inspecting the PDF proved it is a rebuilt **248-page** document (`Unit 7 - 12.cdr`, created **2026-09-21**, 90.8 MB) vs. Drive's **280-page** PDF (created **2018-04-06**, 20.6 MB).
   - Several 2025/2026 PECTAA PDFs are vector-outlined CorelDRAW exports whose extractable text layer contains **only** `"Web version of PECTAA textbook Not for sale"` — meaning title/copyright/imprint pages must be visually inspected as rendered images by a human reviewer before approving an edition.

---

## 2. Class-by-Class Edition Comparison (Classes 9–12 Core Subjects)

| Class | Subject | Medium | Drive Library (`Catalogue.csv`) | Official PECTAA (`curriculum-compliance`) | Status & Required Action |
|---|---|---|---|---|---|
| **Class 9** | Physics | EM | `Physics English Medium 2025-26` (`14TEL4po…`, 200p, PDF created `2025-01-30`) | `Physics 9 (EM)` (`1Afzgg1s…`) — different Drive ID | **UNRESOLVED / VERIFY:** Visually inspect title/copyright pages of both PDFs to confirm if `1Afzgg1s…` is a newer 2026-27 revision. |
| **Class 9** | Physics | UM | Not downloaded in Drive `Class 09` | `Physics 9 (UM)` (`17UbTKUK…`) | **MISSING ON DRIVE:** Sync/add and inspect copyright page. |
| **Class 9** | Chemistry | EM | `Chemistry English Medium 2025-26` (`1OY1Unpm…`, 192p) | Exact ID match (`1OY1Unpm…`) | **MATCHES PECTAA LINK:** Requires visual copyright-page review & admin approval. |
| **Class 9** | Chemistry | UM | Older/missing in Drive | `Chemistry 9 (UM) 03.09.26` (`1sbP5nny…`) | **MISSING/OUTDATED ON DRIVE:** Add newer 03.09.26 PDF and inspect copyright page. |
| **Class 9** | Biology | EM | `Biology English Medium 2025-26` (`1rH5qC3F…`, 180p) | Exact ID match (`1rH5qC3F…`) | **MATCHES PECTAA LINK:** Requires visual copyright-page review & admin approval. |
| **Class 9** | Biology | UM | Older/missing in Drive | `Biology 9 (UM) 03.09.26` (`1LxUO75k…`) | **MISSING/OUTDATED ON DRIVE:** Add newer 03.09.26 PDF and inspect copyright page. |
| **Class 9** | Mathematics | EM / UM | `Math EM/UM 2025-26` (`1IHxM96F…` / `1uSduNMy…`, 288p); 2020 Sci Math failed | PECTAA updated links | **UNRESOLVED / VERIFY:** Compare PDF copyright pages against PECTAA current Grade 9 Math links. |
| **Class 9** | Computer Science | EM | `Computer Science EM 2025-26` (`1K9AWmNI…`, 264p) | `Computer (EM) 2025-26` (`1K9AWmNI…`) + `Computer and Entrepreneur 9 (2026-27)` (`1C8pGmjC…`) | **NEWER EDITION ON PECTAA:** Confirm whether 2026-27 supersedes 2025-26 on copyright page before approving. |
| **Class 10** | Physics | EM | `Physics EM Class 10` (`1ZUhUAkG…`, 201p, created `2018-03-23`) | `Physics 10 (EM) (2026-27)` (`1hKqLk92…`, 204p, created `2026-09-21`) | **OUTDATED ON DRIVE (CONFIRMED BY PDF):** Replace/add 2026-27 PDF; do NOT approve 2018 copy as current. |
| **Class 10** | Physics | UM | Missing / older | `Physics 10 (UM) (2026-27)` (`1EHcirit…`) | **MISSING ON DRIVE:** Add 2026-27 PDF and inspect copyright page. |
| **Class 10** | Mathematics | EM | `Math (Sc) EM 2020` (`1qdbKbuu…`, 280p, created `2018-04-06`) | `Math 10 (EM)` (`1MKYcHg2…`, 248p, created `2026-09-21`) | **OUTDATED ON DRIVE (CONFIRMED BY PDF):** Despite no year in PECTAA link label, PDF is a rebuilt Sept 2026 edition. |
| **Class 10** | Mathematics | UM | `Math (Sc) UM 2020` (`1jOIZC6B…`) | `Math 10 (UM)` (`1v8x9tS8…`) | **OUTDATED ON DRIVE:** Add PECTAA PDF and inspect copyright page. |
| **Class 10** | Biology | EM / UM | `Biology EM/UM 2020` (`1_ZseEY6…` / `14MARLXT…`) | `Biology EM (2026-27)` (`1-8TsnRf…`), `Biology 10 UM (2026-27)` (`10Vy5cqK…`) | **OUTDATED ON DRIVE:** Add 2026-27 PDFs and inspect copyright pages. |
| **Class 10** | Chemistry | EM / UM | `Chemistry EM` (old `1Dc3uLt6…`) | `chemistry 10 UM (2026-27)` (`1O30gCpT…`) + Tech EM/UM 2026-27 | **OUTDATED / PARTIAL:** Verify EM 2026-27 availability on PECTAA; do not approve old copy. |
| **Class 10** | Computer Science | EM / UM | Old EM (`1yKlB9hK…`) & UM 2023-24 (`1IAobikF…`) | `Computer Science 10 (2026-27)` (`1bfJ7yer…`) & `Computer 10 (2026-27)` (`1poWHPGD…`) | **OUTDATED ON DRIVE:** Add 2026-27 PDFs and inspect copyright pages. |
| **Class 10** | English / Urdu / Pak Studies | EM / UM | Old `11dohkOX…` / `18tSuH5M…` / 2020–2023-24 | `English 10 (2026-27)` (`1DIhnZpX…`), `Urdu 10 (2026-27)` (`1rvX2aIf…`), `Pak Studies 10 EM/UM` (`1-4tyA97…` / `1HeCYkhQ…`) | **OUTDATED ON DRIVE:** Add 2026-27 PDFs and inspect copyright pages. |
| **Class 11** | All Core Subjects (Eng, Urdu, Islamiyat, Phy, Math, Bio, Chem, CS, Stats) | EM / UM | **MISSING** (`Failed_Downloads_Report.csv`: no links listed at archive time) | **NOW LISTED ON PECTAA:** 2025-26 editions (`English 11`, `Islamiyat 11`, `Urdu 11`, `Physics 11`, `Math 11`, `Biology 11`, `Chemistry 11`, `Computer 11`) + `Urdu (15.10.2026)` | **CRITICAL GAP ON DRIVE:** Entire Class 11 folder must be downloaded from PECTAA, inspected, and synced before Class 11 `reviewed_only` papers can be authored. |
| **Class 12** | Physics | EM | **FAILED DOWNLOAD** (`Physics 2022`, `status=failed`, 0p) | `Physics (27.08.2026)` (`1j0fVpaa…`, 180p, created `2026-08-24`, 152.3 MB) | **MISSING ON DRIVE (CONFIRMED BY PDF):** Add 27.08.2026 PDF and inspect copyright page. |
| **Class 12** | Mathematics | EM | `Math 2020` (`1WDl6Vy0…`) | `Mathematics (27.08.2026)` (`1Dm1yRrW…`, 320p, created `2026-08-25`, 62.9 MB) | **OUTDATED ON DRIVE (CONFIRMED BY PDF):** Add 27.08.2026 PDF and inspect copyright page. |
| **Class 12** | Biology / Computer / English / Urdu / Pak Studies | EM / UM | `2020` / `2023-24` editions in Drive `Class 12` | New **`(27.08.2026)`** editions on PECTAA (`1e5B3_0-…`, `1EYvLvQl…`, `1SUNMFPt…`, `16VYW69k…`, `1TQuTcoS…`, `1WICBpbp…`) | **OUTDATED ON DRIVE:** Add 27.08.2026 PDFs and inspect copyright pages. |
| **Class 12** | Chemistry / Statistics | EM | `Chemistry 2020` / `Statistics 2020` | `Chemistry (EM) 2020`, `Statistics 2020` | **UNRESOLVED / VERIFY:** Confirm copyright pages & PECTAA ALP 2026-27 smart-syllabus notifications for any deleted topics. |
| **Cambridge (O/IGCSE/A)** | All Subjects | EM | Listed in legacy `books_catalog.json` (124 entries, PDFs not in Git) | Governed by CAIE syllabi (not PECTAA) | **UNRESOLVED:** `edition_policy.py` currently only accepts `pectaa.edu.pk` / `pctb.punjab.gov.pk` HTTPS URLs; Cambridge syllabus verification requires a documented policy decision if `CURRENT_TEXTBOOKS_ONLY=1` applies to CAIE levels. |

---

## 3. Direct PDF Inspection Evidence (`pymupdf`)

| Sample | Drive File ID | Pages | Size | PDF Metadata `creationDate` / `title` | Extracted Text Evidence (Pages 1–4) |
|---|---|---:|---:|---|---|
| Drive Class 09 Physics EM (`2025-26`) | `14TEL4poDp5vvAP7JZ3dYXJ4U_9fPexm3` | 200 | 38.0 MB | `D:20250130142219` / `PDF Compressor` | Rasterized/outlined artwork (no selectable text on pages 1–4; requires visual title/copyright image check). |
| Drive Class 10 Physics EM (old) | `1ZUhUAkGyAxbVAWIWNF6G3m1q4HTWk604` | 201 | 31.1 MB | `D:20180323170404+05'00'` / `""` | Selectable text starts directly at `Unit 10 SIMPLE HARMONIC MOTION AND WAVES` (old 2018 PCTB curriculum, no copyright page embedded). |
| PECTAA Class 10 Physics EM (`2026-27`) | `1hKqLk92UoWm_jOuDnr4hGYhXlmymUMxd` | 204 | 74.6 MB | `D:20260921164055+05'00'` / `Physics 10 ( Chapter 21).cdr` | Outlined artwork + `"Web version of PECTAA textbook Not for sale"` text layer (confirmed brand-new Sept 2026 PECTAA PDF). |
| Drive Class 10 Math EM (`2020`) | `1qdbKbuuHT80byq6gO1i6l6konU0lAoDW` | 280 | 20.6 MB | `D:20180406120655+05'00'` / `""` | Scanned/image pages from April 2018 build (280 pages). |
| PECTAA Class 10 Math EM (new) | `1MKYcHg2WdNDIjqeD2JFKpcs_79oZ_3fq` | 248 | 90.8 MB | `D:20260921170243+05'00'` / `Unit 7 - 12.cdr` | Outlined artwork + `"Web Version of PECTAA of Textbook Not for Sale"` (confirmed rebuilt Sept 2026 PDF despite undated link label). |
| PECTAA Class 12 Physics (`27.08.2026`) | `1j0fVpaaMbChf0LYUdiizmSq5ZKy7myyP` | 180 | 152.3 MB | `D:20260824150615+05'00'` / `00-Content.cdr` | Outlined artwork + `"Web version of PECTAA textbook Not for sale"` (confirmed Aug 2026 build; replaces Drive's failed 2022 download). |
| PECTAA Class 12 Math (`27.08.2026`) | `1Dm1yRrWyxA7xxXvTDQGpu8C5AONdAsPb` | 320 | 62.9 MB | `D:20260825171629Z` / `PDF Compressor` | Outlined artwork + `"Web version of PECTAA textbook Not for sale"` (confirmed Aug 2026 build). |

---

## 4. Application Enforcement Verification

Verified in `tests/test_external_review.py` and `tests/test_qa_textbook_policy.py`:
- Under `PTS_CURRENT_TEXTBOOKS_ONLY=1`, new paper generation accepts **only** `reviewed_only` mode and questions linked to a `published`, `active`, reviewer-approved **current** edition (`source_book_id`, matching `textbook_edition`, non-empty `source_page_ref`).
- Approval requires an official `https://pectaa.edu.pk` or `https://pctb.punjab.gov.pk` source URL and snapshots the file's `drive_md5`, `drive_modified_at`, and `size_bytes`.
- If the current edition has no reviewed questions, is marked `missing`/`archived`, or changes its `drive_md5`/`size_bytes`/`drive_modified_at`, generation **and** individual question replacement return a clear shortage (`422` / `ValueError`, **0 credits charged**) and **never fall back** to an older edition (`2020`) or generic filler.
- Previously saved papers remain fully readable and downloadable even after a textbook is archived or marked missing.

## 5. Unresolved Items / Content Blockers Before Production

1. **Drive Library Refresh Required:** Upload the missing Class 11 books and new 2026-27 Class 9/10/12 PECTAA PDFs to the Drive folder, then run Admin → Drive Sync and visually review each PDF's copyright/imprint page before approving `Verified current edition`.
2. **Reviewed Question Authoring Required:** Because `PTS_CURRENT_TEXTBOOKS_ONLY=1` is now the production default, new paper generation will intentionally return a `422` shortage for every class/subject until reviewed, page-cited questions linked to approved current editions are authored and approved.
3. **Cambridge (O Level / IGCSE / A Level) Policy:** `edition_policy.py` currently whitelists only `pectaa.edu.pk` and `pctb.punjab.gov.pk` HTTPS URLs. If Cambridge levels are enabled under `PTS_CURRENT_TEXTBOOKS_ONLY=1`, `cambridgeinternational.org` should be added to the allowed official syllabus source hosts (or CAIE levels given a documented exception).
4. **PECTAA Smart Syllabus (AY 2026-27 ALP):** PECTAA published November 2026 Smart Syllabus / ALP notifications listing deleted topics/exercise questions for Grades 9–11; content reviewers should exclude deleted topics when tagging reviewed questions.

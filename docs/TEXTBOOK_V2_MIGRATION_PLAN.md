# ITONIX Punjab Textbooks V2 — Forensic Comparison, Google Drive Upload Plan & Test Studio Integration Plan

> **Inspected Local Folder:** `C:\Users\Saad\Downloads\ITONIX Punjab Textbooks V2`  
> **Compared Against:**
> 1. Google Drive V1 (`https://drive.google.com/drive/folders/19dv241mY6lhMMCa6ARYEPdFe7C-SvgCv`, `Catalogue.csv` — 213 rows)
> 2. Official PECTAA Portal (`https://pectaa.edu.pk/curriculum-compliance/` — 332 official e-book links)
> 3. Test Studio Repository (`src/punjab_test_studio/data/books_catalog.json` & `syllabus.json`)

---

## 1. What Is Inside `ITONIX Punjab Textbooks V2`

The local V2 folder contains **12 ZIP archives** (**4.31 GB compressed**, **115 PDFs / 4.01 GB uncompressed**, 0 extracted folders, 0 CSV/JSON manifest files):

| Archive | PDFs | Uncompressed Size | Test Studio Relevance |
|---|---:|---:|---|
| `punjab-textbooks-grade-1.zip` .. `grade-8.zip` (8 ZIPs) | 64 | 1,848.9 MB | Reference archive only (Test Studio covers Classes 9–12, ICS 1–2, O/IGCSE/A Level). |
| `punjab-textbooks-class-9.zip` | 20 | 701.8 MB | **Level `9`** (9 syllabus subjects). |
| `punjab-textbooks-class-10.zip` | 13 | 729.6 MB | **Level `10`** (9 syllabus subjects). |
| `punjab-textbooks-class-11.zip` | 9 | 394.0 MB | **Levels `11` & `ics1`** (8 + 7 syllabus subjects). **New — completely missing in Drive V1!** |
| `punjab-textbooks-class-12.zip` | 9 | 432.8 MB | **Levels `12` & `ics2`** (8 + 7 syllabus subjects). **Fixes Drive V1's failed/2020 books!** |
| **Total** | **115** | **4,107.1 MB (4.01 GB)** | **51 PDFs (2.20 GB)** directly serve Test Studio Classes 9–12 & ICS. |

---

## 2. Forensic PDF & Edition Comparison (V2 vs. Drive V1 vs. Official PECTAA)

Every one of the **51 Class 9–12 PDFs** in V2 was inspected via `pymupdf` (page counts, PDF creation timestamps, internal text/watermarks, SHA-256 hashes, and rendered title/copyright/contents pages):

### 2.1 Major Improvements in V2 Over Drive V1
1. **Class 10 Upgraded from 2018/2020 PCTB to 2026-27 PECTAA (NCP-2023 Experimental Edition):**
   - Verified directly on rendered copyright & contents pages:
     - `class-10/physics-em.pdf` (204p): Official **PECTAA NCP-2023 Experimental Edition** (Chapters 10–21: *Thermal Physics* → *Space and Environment* + Pairing Scheme). Replaces Drive V1's March 2018 copy!
     - `class-10/mathematics-em.pdf` (248p): Official **PECTAA NCP-2023 Experimental Edition** (Units 1–12: *Complex Numbers* → *Probability*). Replaces Drive V1's April 2018 280-page copy!
     - Also upgrades Class 10 Biology (EM/UM), Chemistry (EM/UM), Computer Science (EM/UM), English, Urdu, and Pakistan Studies (EM/UM) to 2026 builds.
2. **Class 11 Added in Full (9 PDFs — Was 0 PDFs in Drive V1):**
   - Includes **2025-26 PECTAA NCP-2023 Experimental Edition** books for Biology (282p), Chemistry (344p), Computer Science (144p), English (168p), Islamiat (140p), Mathematics (312p), Physics (276p — verified visually on copyright page), Urdu (156p), plus Tarjuma-tul-Quran (152p).
3. **Class 12 Upgraded from 2020 / Failed Downloads to 2026-27 PECTAA (NCP-2023):**
   - `class-12/physics.pdf` (186p): Official **PECTAA NCP-2023 Experimental Edition** (Chapters 1–9: *Thermal Physics*, *Simple Harmonic Motion*, *Physical Optics*, *Electrostatics*, *Alternating Current*, *Quantum Physics*, *Nuclear and Particle Physics*, *Medical Physics*, *Space and Environment*). Fixes Drive V1's broken `0`-page failed download!
   - `class-12/mathematics.pdf` (320p, created `2026-08-25`): Exact official clean PECTAA August 2026 release (`Web version of PECTAA textbook Not for sale`).
   - Also upgrades Class 12 Biology (252p), Chemistry (266p), Computer Science (147p), English (165p), Pak Studies (100p), and Urdu (156p).
4. **100% Byte-Size Match With `books_catalog.json`:**
   - All 51 Class 9–12 PDFs in V2 already match entries in `src/punjab_test_studio/data/books_catalog.json` (`pctb/class-9/..` through `pctb/class-12/..`), while pruning the 34 redundant Class 9 third-party duplicates (`*-ilmkidunya.pdf`, `*-ustad.pdf`, `*-maryamnotes.pdf`, `*-studyworld.pdf`) that cluttered `books_catalog.json`.

### 2.2 Issues, Watermarks & Missing Books Found in V2 (Must Clean Before/During Upload)

| Issue Category | Exact Files Affected in V2 | Recommended Action Before Publishing |
|---|---|---|
| **1. Third-party website / scanner watermarks** (`www.taleem360.com`, `studyplusplus.com`, `CamScanner`) | **24 of 51 PDFs:**<br>• **Class 9 (3):** `islamiat-new.pdf`, `maths-em.pdf`, `physics-em-taleem.pdf`<br>• **Class 10 (12):** `biology-em/um`, `chemistry-em/um`, `computer-science-em/um`, `english`, `mathematics-em`, `pak-studies-um` (`taleem360`), `pak-studies-em` (`studyplusplus.com`), `physics-em`, `urdu`<br>• **Class 11 (2):** `chemistry.pdf`, `computer-science.pdf`<br>• **Class 12 (7):** `biology`, `chemistry`, `english`, `pak-studies`, `physics`, `urdu`, and **`computer-science.pdf` (`CamScanner` scan!)** | The underlying textbook pages are the real PECTAA NCP-2023 editions, **but** serving `taleem360` / `CamScanner` watermarks to paid teachers is undesirable when **clean official unwatermarked PECTAA PDFs** are available directly on `https://pectaa.edu.pk/curriculum-compliance/` (e.g. Grade 12 `Computer (27.08.2026)` `1EYvLvQlb20T9ZGxL7wcxZhgVJtSf1Rlr` and Grade 10 `2026-27` official Drive links). Replace watermarked files with clean PECTAA originals where available. |
| **2. Duplicate & outdated 2018–2023 books inside `class-9.zip`** | • `chemistry-em.pdf` (**2018** Caravan Book House, 152p) vs `chemistry-em-new.pdf` (**2025** PCTB, 192p)<br>• `islamiat-snc-2026.pdf` (misleading filename — actually **March 2023** 105p!) vs `islamiat-new.pdf` (**Jan 2025** 170p)<br>• `physics-em.pdf` (198p, 8.7 MB) vs `physics-em-taleem.pdf` (200p, 36.3 MB)<br>• **Outdated Urdu-Medium Class 9 books:** `physics-um.pdf` (**2019**), `biology-um.pdf` (**2020**), `chemistry-um.pdf` (**2020**), `computer-science-um.pdf` (**2021**) | Keep **only one canonical current edition per subject/medium** in V2 active folders (archive 2018–2023 books separately), and fetch PECTAA's Sept 2026 Urdu-Medium Class 9 updates (`Chemistry 9 UM 03.09.26`, `Biology 9 UM 03.09.26`, `Physics 9 UM`). |
| **3. Missing subjects required by Test Studio `syllabus.json`** | • **Class 9:** `Pakistan Studies` (not in `class-9.zip` — check if merged or in `Class 09-10` on PECTAA)<br>• **Class 10:** `physics-um.pdf` & `mathematics-um.pdf` missing (both available on PECTAA: `1EHcirit…` & `1v8x9tS8…`); `islamiat.pdf` is 2023 (113p)<br>• **Class 11 / `ics1`:** `statistics.pdf` missing (in `books_catalog.json` & PECTAA `13X1QRf4…`)<br>• **Class 12 / `ics2`:** `statistics.pdf` & `islamiat` missing (`Statistics 2020` is in Drive V1 `1OfKr3W7…` & PECTAA `1e5K0Yzb…`) | Download those 4–5 missing official PDFs from PECTAA so **every** subject in Test Studio's `syllabus.json` has a backing textbook. |

---

## 3. Critical Test Studio Codebase Discovery: `syllabus.json` Mismatch!

Inspecting the actual Tables of Contents of the V2 PDFs against `src/punjab_test_studio/data/syllabus.json` revealed a **critical curriculum mismatch**:

- **Level `9` in `syllabus.json`** ALREADY uses the new **NCP-2023 / 2025-26** chapters.
- **Levels `10`, `11`, `12`, `ics1`, and `ics2` in `syllabus.json`** STILL use the **OLD 2006/2018 PCTB chapters**!
  - *Class 10 Physics:* `syllabus.json` lists 9 old chapters (*Simple Harmonic Motion and Waves* … *ICT*), whereas V2 `class-10/physics-em.pdf` has **12 new chapters** (*10. Thermal Physics*, *11. Transfer of Thermal Energy*, *12. Waves*, *13. Sound*, *14. Light*, *15. Electrostatics*, *16. Electricity*, *17. Electromagnetism*, *18. Electromagnetic Induction and Electromagnetic Waves*, *19. Electronics*, *20. Atomic and Nuclear Physics*, *21. Space and Environment*).
  - *Class 10 Mathematics:* `syllabus.json` lists 13 old chapters (*Quadratic Equations*, *Variations*, *Partial Fractions*…), whereas V2 `class-10/mathematics-em.pdf` has **12 new units** (*1. Complex Numbers* … *12. Probability*).
  - *Class 12 / ICS-2 Physics:* `syllabus.json` lists 8 old chapters (*Electrostatics* … *Nuclear Physics*), whereas V2 `class-12/physics.pdf` has **9 new chapters** (*1. Thermal Physics* … *8. Medical Physics*, *9. Space and Environment*).

Because `questions_bank.py`, `patterns.py`, `versions.py`, `api.py`, and the Paper Builder UI all validate chapters strictly against `syllabus.json`, **updating `syllabus.json` (and aligning `level_bank.json`) is mandatory** to use V2 textbooks everywhere in Test Studio!

---

## 4. Step-by-Step Execution Plan & Completed Status

### Phase A — Local V2 Staging, De-duplication & Manifest Generation (**COMPLETED LOCALLY**)
1. Extracted all 12 ZIPs into `C:\Users\Saad\Downloads\ITONIX_Textbooks_V2_Staged\Class 01` .. `Class 12` (**118 active PDFs** across Grades 1–12; **54 active Class 9–12 PDFs** also copied to gitignored `./books/pctb/class-{9,10,11,12}/` for 100% offline local development).
2. Archived the 3 superseded/duplicate Class 9 files (`chemistry-em.pdf` 2018, `islamiat-snc-2026.pdf` March 2023, duplicate `physics-em-taleem.pdf`) plus the replaced CamScanner `Class 12/computer-science.pdf` and truncated 127p `Class 10/computer-science-em.pdf` into `C:\Users\Saad\Downloads\ITONIX_Textbooks_V2_Superseded_Archive\` (outside the sync root).
3. Installed clean official digital PECTAA PDFs from `https://pectaa.edu.pk/curriculum-compliance/` for `Class 10/computer-science-em.pdf` (140p full edition), `Class 12/computer-science.pdf` (144p non-CamScanner), `Class 12/pak-studies-em.pdf` (100p), `Class 09/pak-studies-em.pdf`, `Class 09/pak-studies-um.pdf`, `Class 10/physics-um.pdf`, `Class 10/mathematics-um.pdf`, and `Class 12/statistics.pdf`.
4. Generated verified `C:\Users\Saad\Downloads\ITONIX_Textbooks_V2_Staged\Catalogue.csv` and `Catalogue.json` (`118` rows with exact `relative_path`, `sha256`, `pages`, `bytes`, `level`, `subject`, `medium`, `edition`, `year`, and `source_url`), and updated `parse_untrusted_catalogue()` in `src/punjab_test_studio/web/drive_sync.py` to match path-qualified `Class 11/physics.pdf` vs `Class 12/physics.pdf` without filename collisions.

### Phase B — Safe Google Drive Upload (`19dv241mY6lhMMCa6ARYEPdFe7C-SvgCv`) (**READY TO UPLOAD**)
1. **Preserve Provenance:** Move old Drive V1 folders into an `_Archive_V1` subfolder (outside the active V2 sync folder, or create a clean `V2_Current` Drive folder and point `PTS_GOOGLE_DRIVE_FOLDER_ID` to it). Any missing V1 `drive_file_id` rows are safely marked `sync_status='missing'` without breaking old paper provenance.
2. **Upload Staged Folder + `Catalogue.csv`:** Upload `C:\Users\Saad\Downloads\ITONIX_Textbooks_V2_Staged\` (`Class 01` .. `Class 12` + `Catalogue.csv` + `Catalogue.json`) directly to Google Drive.
3. **Share With Service Account (Private Least-Privilege Access):** Share the Drive folder as **Viewer** with the app's Service Account email (`drive.readonly` scope), then run `/admin/drive` → **Sync / Resume Batch** and approve verified current editions after title/copyright check.

### Phase C — Integrate V2 Everywhere Across Test Studio (**COMPLETED LOCALLY**)
1. **Updated `src/punjab_test_studio/data/syllabus.json`:** Updated Levels `10`, `11`, `12`, `ics1`, and `ics2` to the exact verified PECTAA NCP-2023 (2025-26 / 2026-27) Tables of Contents (and added `Pakistan Studies` to Level `12`).
2. **Aligned `src/punjab_test_studio/data/books_catalog.json` & `books/books_catalog.json`:** Replaced the noisy 124-entry catalog with 84 clean canonical entries (29 active Cambridge + 55 canonical V2 Punjab entries across Classes 9–12 with `edition`, `medium`, `pages`, `sha256`, and `bank_subject_key`).
3. **Aligned `level_bank.json` & `bank_alias.json`:** Added full 25+25+8 NCP-2023 banks for `10|Computer Science` and `12|Pakistan Studies` (aliased to `ics2|Pakistan Studies`) and routed `ics1|Computer Science` / `ics2|Computer Science` to the NCP-2023 Class 11 & 12 Computer Science banks (`scripts/check_bank.py` passes all **69** level/subject combinations).
4. **Added Teacher Textbook Library UI (`/library`):** Added `GET /library` (`src/punjab_test_studio/web/templates/library.html`), navigation link in `base.html`, 150 MB Drive PDF streaming limit in `download_authorized_library_book`, and query-parameter pre-selection (`/?level=...&subject=...&medium=...`) in the Paper Builder.

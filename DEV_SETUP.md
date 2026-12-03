# Punjab Test Studio — Setup Guide (Doosre laptop pe kaise chalayein)

---

## ⚡ Quick steps (Roman Urdu)

### Windows — sab se aasaan tareeqa (double-click)

1. **ZIP extract karein** — `punjab-test-studio.zip` pe right-click → **Extract All**. (ZIP ke andar se direct na chalayein.)
2. **Python install karein** (sirf pehli dafa) — https://www.python.org/downloads/ se Python 3.10 ya naya version.
   Install ke pehle screen pe **"Add Python to PATH"** ka box zaroor tick karein.
3. Extract kiye hue folder mein **`START_WINDOWS.bat`** pe double-click karein.
   - Pehli dafa ye khud `.venv` banata hai aur Flask install karta hai — is ke liye **internet chahiye** (1–2 minute).
   - Phir browser khud khul jayega: **http://127.0.0.1:5000**
4. Jab tak app use kar rahe hain, **kala (terminal) window band na karein**. Band karne se app band ho jati hai.
5. Agli dafa sirf `START_WINDOWS.bat` double-click — internet ki zaroorat nahi.

> **Windows ne "Windows protected your PC" dikhaya?** → **More info** → **Run anyway**.
> **Port 5000 busy hai?** → neeche "Port change" dekhein.

### Mac / Linux

1. ZIP extract karein.
2. Terminal kholein, folder mein jayein aur chalayein:
   ```bash
   bash START_LINUX_MAC.sh
   ```
3. Browser mein kholein: **http://127.0.0.1:5000**

### App ke pages

| Page | Link |
|------|------|
| Paper banana (home) | http://127.0.0.1:5000/ |
| Saved tests | http://127.0.0.1:5000/saved |
| Admin Panel | http://127.0.0.1:5000/admin |
| API check | http://127.0.0.1:5000/api/v1/health |

### Login?

**Koi account / sign-up nahi hai.** Paper banane ke liye login nahi chahiye.
Sirf **Admin Panel** pe password lag sakta hai — aur by default woh bhi **khula** hai (local use ke liye theek).
Password lagana ho to section 4 dekhein.

---

## 1. What this is (for the developer)

A **Python / Flask** web app that generates test papers (MCQ / short / long) for
Punjab Board classes 9–12, ICS and Cambridge O Level / IGCSE / A Level.

- **Backend:** Python 3.10+ and Flask 3 (the only runtime dependency)
- **Frontend:** server-rendered Jinja templates + one CSS file + one small vanilla JS file. **No Node / npm build step.**
- **Data:** JSON question banks in `src/punjab_test_studio/data/`. **No database.**
- **Extras:** JSON REST API (`/api/v1`), Admin Panel (`/admin`), CLI, Tkinter desktop GUI.

Full feature description: [README.md](README.md). Deeper docs: [docs/](docs/).

---

## 2. Manual setup (developer way)

### Windows (PowerShell)

```powershell
cd punjab-test-studio
python -m venv .venv
.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements-dev.txt
python run.py
```

### macOS / Linux

```bash
cd punjab-test-studio
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python run.py
```

Open **http://127.0.0.1:5000**.

### Port change

If port 5000 is already used by something else:

```powershell
$env:PORT="5055"; python run.py          # Windows
```
```bash
PORT=5055 python run.py                  # Mac / Linux
```

### Debug mode (auto-reload on code changes)

```powershell
$env:FLASK_ENV="development"; python run.py
```

---

## 3. Tests and checks

```powershell
python -m pytest              # 45 tests: engine, generators, storage, API, web pages, admin
$env:PYTHONPATH="src"; python scripts/check_bank.py   # every level/subject bank can fill a full paper
```

All tests pass at hand-over.

---

## 4. Admin password and other settings (`.env`)

Every setting is optional. To change one, copy the example file and edit it:

```powershell
copy .env.example .env
```

| Variable | What it does | Default |
|----------|--------------|---------|
| `PTS_ADMIN_PASSWORD` | Empty disables admin. A signed-in account must enter the additional password. API requests use that session and CSRF tokens. | empty |
| `SECRET_KEY` | Signs login sessions and paper links. Set a long random value if the app is shared on a network. | `dev-only-change-me` |
| `HOST` / `PORT` | Bind address for `run.py` | `127.0.0.1` / `5000` |
| `FLASK_ENV` | `development` = debug + auto-reload | `production` |
| `PTS_DATA_DIR` | Folder for the saved-tests library | project folder |
| `PTS_BOOKS_DIR` | Books folder used by the Admin Panel | `./books` |

The app reads `.env` by itself. Restart the app after changing it.

---

## 5. Project structure

```
punjab-test-studio/
├─ START_WINDOWS.bat       # one-click start (Windows)
├─ START_LINUX_MAC.sh      # one-click start (Mac/Linux)
├─ run.py                  # dev server        (python run.py)
├─ wsgi.py                 # production WSGI   (gunicorn wsgi:app)
├─ requirements*.txt
├─ src/punjab_test_studio/
│  ├─ config.py            # settings from env / .env
│  ├─ core/                # paper engine — no Flask code here
│  │  ├─ engine.py         #   generate_paper()
│  │  ├─ generators.py     #   procedural question generators
│  │  ├─ rendering.py      #   paper_text() / key_text()
│  │  ├─ storage.py        #   saved-tests JSON library
│  │  └─ books.py          #   books folder + manual books/questions
│  ├─ data/                # question banks + syllabus (JSON)
│  ├─ interfaces/          # CLI, Tkinter GUI, notebook helpers
│  └─ web/
│     ├─ app.py            # Flask app factory + error pages
│     ├─ routes.py         # HTML pages
│     ├─ api.py            # JSON API  (/api/v1)
│     ├─ admin.py          # Admin Panel (/admin, /api/v1/admin)
│     ├─ templates/        # Jinja HTML
│     └─ static/           # app.css, app.js, favicon
├─ tests/                  # pytest suite
├─ scripts/                # check_bank.py, import_books.py
├─ docs/                   # API, architecture, deployment, admin docs
├─ books/                  # (empty) place for textbook PDFs
└─ backups/                # old question-bank snapshots (reference only)
```

Rule of thumb: **all question logic is in `core/`**; web, CLI and GUI only call it.

Other ways to run: `python -m punjab_test_studio --cli` (terminal version),
`python -m punjab_test_studio` (desktop window), `docker compose up --build` (Docker).

---

## 6. Troubleshooting

| Problem | Fix |
|---------|-----|
| `python is not recognized` | Python install nahi hua ya "Add to PATH" tick nahi tha. Python dobara install karein aur box tick karein. |
| `START_WINDOWS.bat` says setup failed | Internet check karein (pehli dafa Flask download hota hai), phir dobara chalayein. |
| Browser khula lekin page nahi aaya | Terminal window dekhein — error wahan likha hoga. Ya port busy hai: port change karein. |
| `Activate.ps1 cannot be loaded` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` chalayein, ya `START_WINDOWS.bat` use karein. |
| Copied folder from another PC and it fails | `.venv` folder delete karein aur dobara `START_WINDOWS.bat` chalayein (`.venv` har PC pe naya banta hai). |

---

## 7. Changes made in this hand-over

**Bugs fixed**

- Windows path bug: uploaded/manual book files were saved as `manual\file.pdf`, and every present
  catalog PDF showed up twice on Windows (`as_posix()` in `core/books.py`). This was also a failing test.
- Paper links broke after a server restart — tokens are now stateless and signed (`web/routes.py`).
- `.gitignore` had `data/`, which also hid `src/punjab_test_studio/data/` (the whole question bank) from git.
- `POST /api/v1/admin/books/upload` crashed with a 500 when the title was missing — now returns 400.
- Wrong form values (e.g. text in a number field) showed a raw Flask error — now a friendly 400 page naming the field.
- Marks inputs allowed 0, but the engine rejects 0 → inputs now start at 1.
- "Import books" result was passed to the books page but never shown — now shown as a notice.
- Folder-only PDFs showed a Delete button that always failed with 404 — button now only on manual books.
- `.env` file was documented but never loaded — now loaded automatically.
- Generated-paper memory cache is now capped (was unbounded).
- Test config isolated from a developer's `.env` (admin password / books dir).

**UI fixes**

- Only the home page had the new design; Paper, Saved tests, Admin (dashboard, books, questions, login)
  and error pages were unstyled. All pages now share the same card / table / button design.
- CSS had two overlapping layers (old + "modern" overrides). Merged into one clean stylesheet.
- Active page highlighted in the navigation; sticky header.
- Mobile: menu closes on outside tap; wide tables scroll inside their card.
- Paper-type presets show their counts and highlight the selected one; chapter "Select all / Clear" buttons.
- Chapter/subject loading shows a message and handles network errors.
- Generate button shows "Generating…" and prevents double submit.
- Delete actions ask for confirmation.
- Admin "Add question" hides MCQ option fields for short/long questions.
- Print: answer key starts on a new page; buttons/header hidden.

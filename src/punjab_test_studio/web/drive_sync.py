"""Least-privilege, folder-restricted, resumable Google Drive metadata synchronization.

Important operational boundaries:
- Uses ``drive.readonly`` scope with a server-side Service Account (supports private folders).
- Stores metadata and stable ``drive_file_id`` references in PostgreSQL/SQLite; NEVER copies
  the ~7.37 GB textbook library into Git or Vercel Blob.
- Executes in bounded paginated batches suitable for Vercel serverless limits, persisting
  exact ``cursor_json`` state for safe resume after interruption.
- Treats Drive filenames, folder names, and catalogue files strictly as untrusted data.
- Synchronization imports book metadata/references only; it does NOT run OCR or extract questions.
"""

import csv
from io import StringIO
import json
from pathlib import Path
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from flask import current_app

from .audit import record_audit_event
from .database import db
from .permissions import CONTENT_ADMIN_ROLES, has_platform_role
from .time_utils import format_display_time, parse_utc, utc_now

DRIVE_FOLDER_MIME = "application/vnd.google-apps.folder"
DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
DRIVE_READONLY_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
CATALOGUE_EXTS = (".json", ".csv")
_FOLDER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
MAX_RETRY_ATTEMPTS = 3


class DriveSyncError(RuntimeError):
    """Raised when Drive configuration, auth, or API transport fails."""


class DriveTransientError(DriveSyncError):
    """Retryable Drive API error (e.g. HTTP 429 or 5xx)."""


def _sanitize_untrusted_text(value: str, max_len: int = 300) -> str:
    """Strip control characters and bound length for untrusted Drive metadata."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value or "")).strip()
    return cleaned[:max_len]


def _infer_book_metadata(name: str, rel_path: str) -> dict:
    """Best-effort metadata hints from untrusted path/name (marked draft for admin review)."""
    combined = (rel_path + "/" + name).lower()
    level = ""
    for pat, lvl in (
        (r"class[\s_-]*0?9\b", "9"), (r"class[\s_-]*10\b", "10"),
        (r"class[\s_-]*11\b", "11"), (r"class[\s_-]*12\b", "12"),
        (r"o[\s_-]*level", "olevel"), (r"igcse", "igcse"), (r"a[\s_-]*level", "alevel"),
    ):
        if re.search(pat, combined):
            level = lvl
            break
    medium = ""
    if re.search(r"urdu[\s_-]*medium|\bum\b", combined):
        medium = "Urdu Medium"
    elif re.search(r"english[\s_-]*medium|\bem\b", combined):
        medium = "English Medium"
    stem = Path(name).stem.replace("-", " ").replace("_", " ").strip()
    return {
        "title": _sanitize_untrusted_text(stem.title() or name, 280),
        "level": level,
        "medium": medium,
    }


def parse_untrusted_catalogue(raw_bytes: bytes, filename: str) -> dict[str, dict]:
    """Parse JSON or CSV catalogue metadata strictly as inert data keyed by drive_id, path, and unique filename."""
    if not raw_bytes or len(raw_bytes) > 2 * 1024 * 1024:
        return {}
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    entries = {}
    bare_counts: dict[str, int] = {}
    bare_entries: dict[str, dict] = {}
    lower = filename.lower()

    def _register_row(row: dict) -> None:
        meta = {
            "title": _sanitize_untrusted_text(row.get("title", ""), 280),
            "level": _sanitize_untrusted_text(row.get("level", ""), 32),
            "subject": _sanitize_untrusted_text(row.get("subject", ""), 120),
            "medium": _sanitize_untrusted_text(row.get("medium", ""), 64),
            "edition": _sanitize_untrusted_text(row.get("edition", ""), 120),
            "year": _sanitize_untrusted_text(row.get("year", ""), 32),
        }
        if row.get("source_url"):
            meta["source_url"] = _sanitize_untrusted_text(row.get("source_url", ""), 300)
        if row.get("sha256"):
            meta["sha256"] = _sanitize_untrusted_text(row.get("sha256", ""), 80)
        if row.get("pages"):
            meta["pages"] = _sanitize_untrusted_text(row.get("pages", ""), 16)

        did = str(row.get("drive_file_id") or "").strip().lower()
        rel = str(row.get("relative_path") or "").replace("\\", "/").strip().strip("/").lower()
        fpath = str(row.get("file") or "").replace("\\", "/").strip().strip("/").lower()
        fname = str(row.get("filename") or Path(rel or fpath).name).strip().lower()

        if did:
            entries[did] = meta
        if rel:
            entries[rel] = meta
        if fpath:
            entries[fpath] = meta
        if fname:
            bare_counts[fname] = bare_counts.get(fname, 0) + 1
            bare_entries[fname] = meta

    try:
        if lower.endswith(".json"):
            parsed = json.loads(text)
            rows = parsed if isinstance(parsed, list) else (parsed.get("books") if isinstance(parsed, dict) else [])
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, dict):
                        _register_row(row)
        elif lower.endswith(".csv"):
            reader = csv.DictReader(StringIO(text))
            for row in reader:
                if isinstance(row, dict):
                    _register_row(row)
    except (ValueError, csv.Error):
        return {}

    for fname, count in bare_counts.items():
        if count == 1 and fname not in entries:
            entries[fname] = bare_entries[fname]
    return entries


class GoogleDriveClient:
    """Server-side read-only Google Drive API v3 client using a Service Account."""

    def __init__(self, credentials_json: str):
        if not credentials_json:
            raise DriveSyncError(
                "Google Drive credentials are not configured (set PTS_GOOGLE_DRIVE_CREDENTIALS_JSON)."
            )
        self._credentials_raw = credentials_json
        self._access_token = None
        self._token_expiry = 0.0

    def _get_token(self) -> str:
        if self._access_token and time.time() < self._token_expiry - 60:
            return self._access_token
        try:
            from google.auth.transport.requests import Request
            from google.oauth2 import service_account
        except ImportError as exc:
            raise DriveSyncError(
                "Install google-auth (pip install google-auth) to connect to the live Google Drive API."
            ) from exc

        raw = self._credentials_raw.strip()
        if raw.startswith("{"):
            info = json.loads(raw)
        else:
            info = json.loads(Path(raw).read_text(encoding="utf-8"))
        creds = service_account.Credentials.from_service_account_info(info, scopes=[DRIVE_READONLY_SCOPE])
        creds.refresh(Request())
        self._access_token = creds.token
        self._token_expiry = creds.expiry.timestamp() if creds.expiry else (time.time() + 3000)
        return self._access_token

    def list_children(self, folder_id: str, page_token: str | None = None, page_size: int = 100) -> dict:
        if not _FOLDER_ID_RE.fullmatch(folder_id):
            raise DriveSyncError("Invalid Drive folder identifier.")
        params = {
            "q": f"'{folder_id}' in parents and trashed = false",
            "pageSize": str(max(1, min(page_size, 100))),
            "fields": "nextPageToken,files(id,name,mimeType,size,md5Checksum,modifiedTime,parents)",
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        }
        if page_token:
            params["pageToken"] = page_token
        url = f"{DRIVE_API_BASE}/files?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self._get_token()}"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:  # nosec B310
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504):
                raise DriveTransientError(f"Drive API transient HTTP {exc.code}") from exc
            raise DriveSyncError(f"Drive API HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise DriveTransientError(f"Drive network error: {exc.reason}") from exc

    def download_file_bytes(self, file_id: str, max_bytes: int = 10 * 1024 * 1024) -> bytes:
        if not _FOLDER_ID_RE.fullmatch(file_id):
            raise DriveSyncError("Invalid Drive file identifier.")
        url = f"{DRIVE_API_BASE}/files/{file_id}?alt=media&supportsAllDrives=true"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self._get_token()}"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # nosec B310
                data = resp.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise DriveSyncError("File exceeds server download streaming limit.")
                return data
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504):
                raise DriveTransientError(f"Drive download transient HTTP {exc.code}") from exc
            raise DriveSyncError(f"Drive download HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise DriveTransientError(f"Drive download network error: {exc.reason}") from exc


def _call_with_retry(fn, *args, **kwargs):
    last_exc = None
    for attempt in range(MAX_RETRY_ATTEMPTS):
        try:
            return fn(*args, **kwargs)
        except DriveTransientError as exc:
            last_exc = exc
            if attempt + 1 < MAX_RETRY_ATTEMPTS:
                time.sleep(0.05 * (attempt + 1))
    raise last_exc


def configured_drive_folder_id() -> str:
    return (current_app.config.get("GOOGLE_DRIVE_FOLDER_ID") or "").strip()


def start_sync_run(*, actor, root_folder_id: str | None = None) -> dict:
    """Create (or return active paused/running) resumable Drive sync run."""
    folder_id = (root_folder_id or configured_drive_folder_id()).strip()
    if not folder_id or not _FOLDER_ID_RE.fullmatch(folder_id):
        raise ValueError("Configure a valid Google Drive folder ID (PTS_GOOGLE_DRIVE_FOLDER_ID) before syncing.")

    now_dt = utc_now()
    with db().transaction():
        existing = db().execute(
            "SELECT * FROM drive_sync_runs WHERE root_folder_id=? AND status IN ('running', 'paused') "
            "ORDER BY id DESC LIMIT 1",
            (folder_id,),
        ).fetchone()
        if existing is not None:
            return dict(existing)

        initial_cursor = {
            "queue": [{"folder_id": folder_id, "path": "", "page_token": None, "depth": 0}],
            "visited_folders": [folder_id],
            "seen_ids": [],
            "catalogue": {},
        }
        row = db().execute(
            "INSERT INTO drive_sync_runs("
            "started_by_user_id, root_folder_id, status, cursor_json, started_at, updated_at"
            ") VALUES (?, ?, 'running', ?, ?, ?) RETURNING id",
            (actor["id"], folder_id, json.dumps(initial_cursor), db().ts(now_dt), db().ts(now_dt)),
        ).fetchone()
        run_id = row["id"]
        record_audit_event(
            action="drive.sync_started",
            target_type="drive_sync_run",
            target_id=run_id,
            actor_user_id=actor["id"],
            metadata={"root_folder_id": folder_id},
            connection=db(),
        )
        created = db().execute("SELECT * FROM drive_sync_runs WHERE id=?", (run_id,)).fetchone()
    return dict(created)


def run_sync_step(run_id: int, *, actor, max_pages: int = 3, client=None) -> dict:
    """Execute one bounded, resumable batch of paginated Drive API discovery."""
    run = db().execute("SELECT * FROM drive_sync_runs WHERE id=?", (run_id,)).fetchone()
    if run is None:
        raise KeyError(run_id)
    if run["status"] == "completed":
        return dict(run)

    drive = client or GoogleDriveClient(current_app.config.get("GOOGLE_DRIVE_CREDENTIALS_JSON") or "")
    pages_processed = 0
    max_pages_clean = max(1, int(max_pages))
    max_folder_depth = 10

    try:
        while pages_processed < max_pages_clean:
            # Read fresh state under a short transaction; fetch network page outside DB lock.
            run_now = db().execute("SELECT * FROM drive_sync_runs WHERE id=?", (run_id,)).fetchone()
            if run_now is None:
                raise KeyError(run_id)
            if run_now["status"] == "completed":
                return dict(run_now)
            cursor = json.loads(run_now["cursor_json"] or "{}")
            queue = list(cursor.get("queue") or [])
            if not queue:
                break
            current = queue[0]
            folder_id = current["folder_id"]
            rel_path = current["path"]
            page_token = current.get("page_token")
            cur_depth = int(current.get("depth") or 0)
            root_folder_id = run_now["root_folder_id"]

            page = _call_with_retry(drive.list_children, folder_id, page_token=page_token)
            pages_processed += 1
            files = page.get("files") or []
            now_dt = utc_now()

            # Pre-download any small inert catalogue files before acquiring DB lock.
            page_catalogues = {}
            for f in files:
                fid = str(f.get("id") or "").strip()
                fname = _sanitize_untrusted_text(f.get("name") or "untitled", 240)
                if fid and fname.lower().endswith(CATALOGUE_EXTS):
                    try:
                        cat_bytes = _call_with_retry(drive.download_file_bytes, fid, max_bytes=2 * 1024 * 1024)
                        page_catalogues.update(parse_untrusted_catalogue(cat_bytes, fname))
                    except DriveSyncError:
                        pass

            with db().transaction():
                db().lock(f"drive-sync:{run_id}")
                run_locked = db().execute("SELECT * FROM drive_sync_runs WHERE id=?", (run_id,)).fetchone()
                if run_locked is None or run_locked["status"] == "completed":
                    return dict(run_locked) if run_locked else {}
                cursor = json.loads(run_locked["cursor_json"] or "{}")
                queue = list(cursor.get("queue") or [])
                if not queue or queue[0].get("folder_id") != folder_id or queue[0].get("page_token") != page_token:
                    # Another concurrent worker already advanced this page; avoid double-counting.
                    continue
                seen_ids = set(cursor.get("seen_ids") or [])
                visited_folders = set(cursor.get("visited_folders") or [root_folder_id])
                catalogue_map = dict(cursor.get("catalogue") or {})
                catalogue_map.update(page_catalogues)
                discovered = int(run_locked["files_discovered"])
                added = int(run_locked["files_added"])
                updated = int(run_locked["files_updated"])

                for f in files:
                    fid = str(f.get("id") or "").strip()
                    if not fid:
                        continue
                    fname = _sanitize_untrusted_text(f.get("name") or "untitled", 240)
                    mime = _sanitize_untrusted_text(f.get("mimeType") or "", 120)
                    item_path = f"{rel_path}/{fname}".lstrip("/")[:500]

                    if mime == DRIVE_FOLDER_MIME:
                        if fid not in visited_folders and cur_depth < max_folder_depth:
                            visited_folders.add(fid)
                            queue.append({"folder_id": fid, "path": item_path, "page_token": None, "depth": cur_depth + 1})
                        continue

                    if fname.lower().endswith(CATALOGUE_EXTS):
                        continue

                    if not (mime == "application/pdf" or fname.lower().endswith(".pdf")):
                        continue

                    discovered += 1
                    seen_ids.add(fid)
                    size_bytes = int(f.get("size") or 0)
                    md5 = _sanitize_untrusted_text(f.get("md5Checksum") or "", 64)
                    mod_dt = parse_utc(f.get("modifiedTime"))
                    hints = _infer_book_metadata(fname, rel_path)
                    cat_hint = catalogue_map.get(fid.lower()) or catalogue_map.get(item_path.lower()) or catalogue_map.get(fname.lower()) or {}

                    title = cat_hint.get("title") or hints["title"]
                    level = cat_hint.get("level") or hints["level"]
                    subject = cat_hint.get("subject") or ""
                    medium = cat_hint.get("medium") or hints["medium"]
                    edition = cat_hint.get("edition") or ""
                    year = cat_hint.get("year") or ""

                    existing = db().execute(
                        "SELECT * FROM library_books WHERE drive_file_id=?", (fid,)
                    ).fetchone()
                    if existing is None:
                        db().execute(
                            "INSERT INTO library_books("
                            "source_type, drive_file_id, drive_folder_id, drive_path, drive_md5, drive_modified_at, "
                            "title, level, subject, medium, edition, year, catalogue_meta_json, "
                            "size_bytes, mime_type, sync_status, publication_status, last_seen_at, created_at, updated_at"
                            ") VALUES ('google_drive', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'application/pdf', "
                            "'pending_review', 'draft', ?, ?, ?)",
                            (
                                fid, root_folder_id, item_path, md5, db().ts(mod_dt),
                                title, level, subject, medium, edition, year,
                                json.dumps(cat_hint, ensure_ascii=False),
                                size_bytes, db().ts(now_dt), db().ts(now_dt), db().ts(now_dt),
                            ),
                        )
                        added += 1
                    else:
                        changed = (
                            existing["drive_md5"] != md5
                            or existing["drive_path"] != item_path
                            or int(existing["size_bytes"] or 0) != size_bytes
                            or existing["sync_status"] == "missing"
                        )
                        new_sync_status = "active" if existing["publication_status"] == "published" else "pending_review"
                        if changed:
                            db().execute(
                                "UPDATE library_books SET drive_path=?, drive_md5=?, drive_modified_at=?, "
                                "size_bytes=?, sync_status=?, last_seen_at=?, updated_at=? WHERE id=?",
                                (item_path, md5, db().ts(mod_dt), size_bytes, new_sync_status,
                                 db().ts(now_dt), db().ts(now_dt), existing["id"]),
                            )
                            updated += 1
                        else:
                            db().execute(
                                "UPDATE library_books SET last_seen_at=? WHERE id=?",
                                (db().ts(now_dt), existing["id"]),
                            )

                next_token = page.get("nextPageToken")
                if next_token:
                    queue[0]["page_token"] = next_token
                else:
                    queue.pop(0)

                new_cursor = {
                    "queue": queue,
                    "visited_folders": sorted(visited_folders),
                    "seen_ids": sorted(seen_ids),
                    "catalogue": catalogue_map,
                }
                db().execute(
                    "UPDATE drive_sync_runs SET cursor_json=?, files_discovered=?, files_added=?, "
                    "files_updated=?, updated_at=? WHERE id=?",
                    (json.dumps(new_cursor), discovered, added, updated, db().ts(now_dt), run_id),
                )

        now_dt = utc_now()
        with db().transaction():
            db().lock(f"drive-sync:{run_id}")
            run_final = db().execute("SELECT * FROM drive_sync_runs WHERE id=?", (run_id,)).fetchone()
            cursor_final = json.loads(run_final["cursor_json"] or "{}")
            queue = list(cursor_final.get("queue") or [])
            seen_ids = set(cursor_final.get("seen_ids") or [])
            root_folder_id = run_final["root_folder_id"]
            discovered = int(run_final["files_discovered"])
            added = int(run_final["files_added"])
            updated = int(run_final["files_updated"])
            marked_missing = int(run_final["files_marked_missing"])
            if not queue:
                # Completed full recursive pass: mark unseen books in this root folder as 'missing'
                # rather than deleting rows, preserving paper & question provenance!
                existing_rows = db().execute(
                    "SELECT id, drive_file_id FROM library_books "
                    "WHERE source_type='google_drive' AND drive_folder_id=? AND sync_status<>'missing'",
                    (root_folder_id,),
                ).fetchall()
                for row in existing_rows:
                    if row["drive_file_id"] not in seen_ids:
                        db().execute(
                            "UPDATE library_books SET sync_status='missing', updated_at=? WHERE id=?",
                            (db().ts(now_dt), row["id"]),
                        )
                        marked_missing += 1

                db().execute(
                    "UPDATE drive_sync_runs SET status='completed', files_marked_missing=?, "
                    "error_summary='', updated_at=?, completed_at=? WHERE id=?",
                    (marked_missing, db().ts(now_dt), db().ts(now_dt), run_id),
                )
                record_audit_event(
                    action="drive.sync_completed",
                    target_type="drive_sync_run",
                    target_id=run_id,
                    actor_user_id=actor["id"],
                    metadata={
                        "root_folder_id": root_folder_id,
                        "discovered": discovered,
                        "added": added,
                        "updated": updated,
                        "marked_missing": marked_missing,
                    },
                    connection=db(),
                )
            else:
                db().execute(
                    "UPDATE drive_sync_runs SET status='paused', updated_at=? WHERE id=?",
                    (db().ts(now_dt), run_id),
                )
    except DriveSyncError as exc:
        now_dt = utc_now()
        with db().transaction():
            db().execute(
                "UPDATE drive_sync_runs SET status='paused', error_summary=?, updated_at=? WHERE id=?",
                (str(exc)[:400], db().ts(now_dt), run_id),
            )
            record_audit_event(
                action="drive.sync_interrupted",
                target_type="drive_sync_run",
                target_id=run_id,
                actor_user_id=actor["id"],
                reason=str(exc)[:300],
                connection=db(),
            )

    final_row = db().execute("SELECT * FROM drive_sync_runs WHERE id=?", (run_id,)).fetchone()
    return dict(final_row)


def review_library_book(book_id: int, *, actor, updates: dict) -> dict:
    """Admin review of Drive/library metadata before publishing entries."""
    if not has_platform_role(actor, CONTENT_ADMIN_ROLES):
        raise PermissionError("Content reviewer or admin role required.")
    now_dt = utc_now()
    with db().transaction():
        book = db().execute("SELECT * FROM library_books WHERE id=?", (book_id,)).fetchone()
        if book is None:
            raise KeyError(book_id)
        pub = str(updates.get("publication_status") or book["publication_status"]).strip()
        if pub not in ("draft", "published", "archived"):
            raise ValueError("publication_status must be draft, published, or archived.")
        title = _sanitize_untrusted_text(updates.get("title") or book["title"], 280)
        if not title:
            raise ValueError("Title cannot be empty.")
        level = _sanitize_untrusted_text(updates.get("level", book["level"]), 32)
        subject = _sanitize_untrusted_text(updates.get("subject", book["subject"]), 120)
        medium = _sanitize_untrusted_text(updates.get("medium", book["medium"]), 64)
        edition = _sanitize_untrusted_text(updates.get("edition", book["edition"]), 120)
        year = _sanitize_untrusted_text(updates.get("year", book["year"]), 32)
        from .edition_policy import approve_edition_metadata
        metadata = approve_edition_metadata(book, dict(updates, edition=edition, level=level, subject=subject, medium=medium), actor['id'])
        db().execute('UPDATE library_books SET catalogue_meta_json=? WHERE id=?', (json.dumps(metadata), book_id))
        sync_status = "active" if (pub == "published" and book["sync_status"] == "pending_review") else book["sync_status"]

        db().execute(
            "UPDATE library_books SET title=?, level=?, subject=?, medium=?, edition=?, year=?, "
            "publication_status=?, sync_status=?, reviewed_by_user_id=?, reviewed_at=?, updated_at=? WHERE id=?",
            (title, level, subject, medium, edition, year, pub, sync_status,
             actor["id"], db().ts(now_dt), db().ts(now_dt), book_id),
        )
        record_audit_event(
            action="library.book_reviewed",
            target_type="library_book",
            target_id=book_id,
            actor_user_id=actor["id"],
            metadata={"publication_status": pub, "level": level, "subject": subject},
            connection=db(),
        )
        row = db().execute("SELECT * FROM library_books WHERE id=?", (book_id,)).fetchone()
    return dict(row)


def list_library_books(*, include_unpublished: bool = False, sync_status: str = "", limit: int = 250) -> list[dict]:
    bounded = max(1, min(int(limit), 500))
    clean_sync = str(sync_status or "").strip()
    if include_unpublished:
        rows = db().execute(
            "SELECT * FROM library_books "
            "WHERE (? = '' OR sync_status = ?) "
            "ORDER BY id DESC LIMIT ?",
            (clean_sync, clean_sync, bounded),
        ).fetchall()
    else:
        rows = db().execute(
            "SELECT * FROM library_books "
            "WHERE publication_status='published' AND sync_status<>'missing' "
            "ORDER BY level, subject, title LIMIT ?",
            (bounded,),
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["last_seen_display"] = format_display_time(item.get("last_seen_at"))
        from .edition_policy import current_approval
        item['current_edition_approved'] = current_approval(item)
        item['edition_source_url'] = json.loads(item['catalogue_meta_json'] or '{}').get('current_edition_review', {}).get('source_url', '')
        out.append(item)
    return out


def list_sync_runs(limit: int = 20) -> list[dict]:
    rows = db().execute(
        "SELECT r.*, u.email AS actor_email "
        "FROM drive_sync_runs r LEFT JOIN users u ON u.id = r.started_by_user_id "
        "ORDER BY r.id DESC LIMIT ?",
        (max(1, min(int(limit), 50)),),
    ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["started_display"] = format_display_time(item.get("started_at"))
        item["completed_display"] = format_display_time(item.get("completed_at"))
        out.append(item)
    return out


def download_authorized_library_book(book_id: int, *, user, client=None) -> tuple[bytes, str]:
    """Check app authorization before serving a private Drive document."""
    book = db().execute("SELECT * FROM library_books WHERE id=?", (book_id,)).fetchone()
    if book is None:
        raise KeyError(book_id)
    is_reviewer = has_platform_role(user, CONTENT_ADMIN_ROLES)
    if book["publication_status"] != "published" and not is_reviewer:
        raise PermissionError("This document is not published for teacher download.")
    if book["sync_status"] == "missing":
        raise FileNotFoundError("This book is currently flagged as missing in Google Drive.")
    if book["source_type"] == "local_catalog" and not current_app.config.get("CLOUD_STORAGE"):
        from ..core.books import books_dir
        meta = json.loads(book["catalogue_meta_json"] or "{}")
        rel = str(meta.get("local_file") or book["drive_path"] or "").replace("\\", "/").lstrip("/")
        base_resolved = books_dir().resolve()
        candidate = (base_resolved / rel).resolve()
        if not rel or not candidate.is_relative_to(base_resolved) or not candidate.is_file():
            raise FileNotFoundError("Local catalog PDF is not present in the books folder.")
        safe_local = re.sub(r"[^A-Za-z0-9._-]+", "-", candidate.name).strip("-.") or f"book-{book_id}.pdf"
        if not safe_local.lower().endswith(".pdf"):
            safe_local += ".pdf"
        return candidate.read_bytes(), safe_local
    if book["source_type"] != "google_drive" or not book["drive_file_id"]:
        raise FileNotFoundError("No Drive reference is attached to this book.")

    drive = client or GoogleDriveClient(current_app.config.get("GOOGLE_DRIVE_CREDENTIALS_JSON") or "")
    data = drive.download_file_bytes(book["drive_file_id"], max_bytes=150 * 1024 * 1024)
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(book["drive_path"] or (book["title"] + ".pdf")).name).strip("-.")
    if not safe_name:
        safe_name = f"book-{book_id}.pdf"
    elif not safe_name.lower().endswith(".pdf"):
        safe_name += ".pdf"
    return data, safe_name

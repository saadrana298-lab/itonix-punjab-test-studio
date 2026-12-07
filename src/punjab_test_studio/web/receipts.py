"""Private receipt validation and storage (local folder or private Vercel Blob)."""

import hashlib
from io import BytesIO
from pathlib import Path
import re
import uuid

from flask import current_app
from PIL import Image, UnidentifiedImageError

MAX_RECEIPT_BYTES = 3_500_000  # 3.5 MB (fits cleanly under Vercel 4 MB limit)
_KEY_RE = re.compile(r"^receipts/[a-f0-9]{32}\.(png|jpg|webp|pdf)$")


def validate_receipt_bytes(data: bytes, filename: str = "") -> dict:
    """Validate receipt size and actual file contents via magic bytes + Pillow/PDF header."""
    if not data:
        raise ValueError("Please attach a payment receipt (PNG, JPEG, WebP, or PDF).")
    if len(data) > MAX_RECEIPT_BYTES:
        raise ValueError("Receipt file must be 3.5 MB or smaller.")

    ext = mime = None
    if data.startswith(b"%PDF-"):
        ext, mime = "pdf", "application/pdf"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        ext, mime = "png", "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        ext, mime = "jpg", "image/jpeg"
    elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext, mime = "webp", "image/webp"
    else:
        raise ValueError("Unsupported receipt file type. Upload a real PNG, JPEG, WebP, or PDF receipt.")

    if ext in ("png", "jpg", "webp"):
        try:
            with Image.open(BytesIO(data)) as img:
                img.verify()
                fmt = (img.format or "").upper()
                expected = {"png": "PNG", "jpg": "JPEG", "webp": "WEBP"}[ext]
                if fmt != expected:
                    raise ValueError("Image format does not match file signature.")
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
            raise ValueError("The uploaded receipt image appears corrupted or invalid.") from exc

    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(str(filename or f"receipt.{ext}")).name).strip("-.")
    if not safe_name:
        safe_name = f"receipt.{ext}"
    return {
        "ext": ext,
        "mime": mime,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "filename": safe_name[:120],
    }


def _local_receipts_dir() -> Path:
    base = Path(current_app.config.get("DATA_DIR") or current_app.instance_path)
    target = base / "private_receipts"
    target.mkdir(parents=True, exist_ok=True)
    return target


def store_receipt(data: bytes, filename: str = "") -> dict:
    """Validate and save a receipt privately; never exposes a public URL."""
    info = validate_receipt_bytes(data, filename)
    key = f"receipts/{uuid.uuid4().hex}.{info['ext']}"
    if current_app.config.get("CLOUD_STORAGE"):
        from vercel.blob import sync as blob
        stored = blob.put_blob(key, data, access="private", content_type=info["mime"])
        storage_key = stored.pathname
    else:
        dest = _local_receipts_dir() / Path(key).name
        dest.write_bytes(data)
        storage_key = key
    info["storage_key"] = storage_key
    return info


def read_receipt(storage_key: str) -> bytes:
    """Load private receipt bytes after strict storage-key validation."""
    if not storage_key or not _KEY_RE.fullmatch(storage_key):
        raise KeyError("Invalid receipt storage key.")
    if current_app.config.get("CLOUD_STORAGE"):
        from vercel.blob import sync as blob
        return blob.get_blob(storage_key, access="private").body
    base = _local_receipts_dir().resolve()
    target = (base / Path(storage_key).name).resolve()
    if target.parent != base or not target.is_file():
        raise KeyError("Receipt file not found.")
    return target.read_bytes()

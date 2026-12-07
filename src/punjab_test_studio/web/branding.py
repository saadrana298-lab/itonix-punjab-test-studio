"""Custom Premium/Institute branding profiles and sanitized raster logo storage."""

from io import BytesIO
from pathlib import Path
import re
import uuid

from flask import current_app
from PIL import Image, UnidentifiedImageError

from .audit import record_audit_event
from .billing import get_entitlement_status
from .database import db
from .institutes import get_active_membership
from .permissions import INSTITUTE_ROLE_OWNER
from .time_utils import utc_now

MAX_LOGO_BYTES = 1_500_000  # 1.5 MB raw upload cap
MAX_LOGO_DIM = 2048
SANITIZED_MAX_WIDTH = 600
_LOGO_KEY_RE = re.compile(r"^logos/[a-f0-9]{32}\.png$")


def sanitize_logo_bytes(data: bytes) -> dict:
    """Validate raster PNG/JPEG/WebP image, reject SVG/non-images, strip metadata, re-encode PNG."""
    if not data:
        raise ValueError("Logo file is empty.")
    if len(data) > MAX_LOGO_BYTES:
        raise ValueError("Logo image must be 1.5 MB or smaller.")

    is_valid_sig = (
        data.startswith(b"\x89PNG\r\n\x1a\n")
        or data.startswith(b"\xff\xd8\xff")
        or (len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )
    if not is_valid_sig:
        raise ValueError("Only raster PNG, JPEG, or WebP logo images are allowed (SVG and remote URLs are not accepted).")

    try:
        with Image.open(BytesIO(data)) as img:
            img.verify()
        with Image.open(BytesIO(data)) as img:
            if (img.format or "").upper() not in ("PNG", "JPEG", "WEBP"):
                raise ValueError("Unsupported logo image format.")
            w, h = img.size
            if w < 16 or h < 16 or w > MAX_LOGO_DIM or h > MAX_LOGO_DIM:
                raise ValueError(f"Logo dimensions must be between 16x16 and {MAX_LOGO_DIM}x{MAX_LOGO_DIM} pixels.")
            rgba = img.convert("RGBA")
            if w > SANITIZED_MAX_WIDTH:
                ratio = SANITIZED_MAX_WIDTH / float(w)
                rgba = rgba.resize((SANITIZED_MAX_WIDTH, max(1, int(h * ratio))), Image.Resampling.LANCZOS)
            out = BytesIO()
            # Re-encoding as fresh PNG strips EXIF/comment/script chunks cleanly.
            rgba.save(out, format="PNG", optimize=True)
            clean_bytes = out.getvalue()
            out_w, out_h = rgba.size
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise ValueError("Logo image is corrupted or unreadable.") from exc

    return {"bytes": clean_bytes, "width": out_w, "height": out_h}


def _local_logos_dir() -> Path:
    base = Path(current_app.config.get("DATA_DIR") or current_app.instance_path)
    target = base / "private_logos"
    target.mkdir(parents=True, exist_ok=True)
    return target


def store_sanitized_logo(raw_bytes: bytes) -> dict:
    sanitized = sanitize_logo_bytes(raw_bytes)
    key = f"logos/{uuid.uuid4().hex}.png"
    if current_app.config.get("CLOUD_STORAGE"):
        from vercel.blob import sync as blob
        stored = blob.put_blob(key, sanitized["bytes"], access="private", content_type="image/png")
        storage_key = stored.pathname
    else:
        dest = _local_logos_dir() / Path(key).name
        dest.write_bytes(sanitized["bytes"])
        storage_key = key
    return {"storage_key": storage_key, "width": sanitized["width"], "height": sanitized["height"]}


def read_logo_bytes(storage_key: str) -> bytes:
    if not storage_key or not _LOGO_KEY_RE.fullmatch(storage_key):
        raise KeyError("Invalid logo key.")
    if current_app.config.get("CLOUD_STORAGE"):
        from vercel.blob import sync as blob
        return blob.get_blob(storage_key, access="private").body
    base = _local_logos_dir().resolve()
    target = (base / Path(storage_key).name).resolve()
    if target.parent != base or not target.is_file():
        raise KeyError("Logo file not found.")
    return target.read_bytes()


def get_branding_profile(*, user_id: int | None = None, institute_id: int | None = None) -> dict | None:
    if institute_id is not None:
        row = db().execute(
            "SELECT * FROM branding_profiles WHERE scope_type='institute' AND institute_id=?",
            (int(institute_id),),
        ).fetchone()
    elif user_id is not None:
        row = db().execute(
            "SELECT * FROM branding_profiles WHERE scope_type='user' AND user_id=?",
            (int(user_id),),
        ).fetchone()
    else:
        return None
    return dict(row) if row else None


def save_branding_profile(
    *,
    user,
    payload: dict,
    logo_bytes: bytes | None = None,
    institute_id: int | None = None,
) -> dict:
    """Save custom branding for an active Premium Teacher or Institute owner (preserves isolation)."""
    if institute_id is not None:
        m = get_active_membership(user["id"], int(institute_id))
        if m is None or m["role"] != INSTITUTE_ROLE_OWNER:
            raise PermissionError("Only the institute owner can configure institute branding.")
        scope_type = "institute"
        target_uid = None
        target_iid = int(institute_id)
    else:
        scope_type = "user"
        target_uid = user["id"]
        target_iid = None

    ent = get_entitlement_status(user, institute_id=target_iid)
    if scope_type == "institute":
        if ent.get("mode") != "institute":
            raise PermissionError(
                "Institute branding requires an active Institute Plan subscription for this institute."
            )
    elif not ent.get("has_custom_branding") or ent.get("mode") != "premium_teacher":
        raise PermissionError(
            "Custom personal branding requires an active Premium Teacher membership. "
            "Saved settings are preserved after expiry, but editing or applying branding on new papers is blocked until renewed."
        )

    if payload.get("logo_url"):
        raise ValueError("Remote logo URLs are not permitted for security reasons. Upload a PNG/JPEG/WebP file instead.")

    display_name = str(payload.get("display_name") or "").strip()[:160]
    address = str(payload.get("address") or "").strip()[:240]
    contact_details = str(payload.get("contact_details") or "").strip()[:160]
    header_note = str(payload.get("header_note") or "").strip()[:160]
    footer_text = str(payload.get("footer_text") or "").strip()[:200]
    watermark_enabled = 1 if str(payload.get("watermark_enabled", "1")).lower() in ("1", "true", "yes", "on") else 0
    watermark_mode = str(payload.get("watermark_mode") or "logo").strip().lower()
    if watermark_mode not in ("logo", "text", "none"):
        raise ValueError("watermark_mode must be logo, text, or none.")
    watermark_text = str(payload.get("watermark_text") or "").strip()[:80]
    try:
        opacity = float(payload.get("watermark_opacity", 0.06))
    except (TypeError, ValueError) as exc:
        raise ValueError("watermark_opacity must be a number between 0.02 and 0.15.") from exc
    opacity = max(0.02, min(0.15, opacity))

    if logo_bytes:
        # Validate logo before acquiring DB lock or persisting files.
        sanitize_logo_bytes(logo_bytes)

    now_dt = utc_now()
    with db().transaction():
        db().lock(f"branding:{scope_type}:{target_iid if scope_type == 'institute' else target_uid}")
        existing = get_branding_profile(user_id=target_uid, institute_id=target_iid)
        logo_key = existing["logo_storage_key"] if existing else ""
        logo_w = int(existing["logo_width"]) if existing else 0
        logo_h = int(existing["logo_height"]) if existing else 0
        if payload.get("remove_logo") in (True, "1", "true"):
            logo_key, logo_w, logo_h = "", 0, 0
        elif logo_bytes:
            stored = store_sanitized_logo(logo_bytes)
            logo_key, logo_w, logo_h = stored["storage_key"], stored["width"], stored["height"]

        if existing is None:
            db().execute(
                "INSERT INTO branding_profiles("
                "scope_type, user_id, institute_id, display_name, address, contact_details, "
                "header_note, footer_text, logo_storage_key, logo_width, logo_height, "
                "watermark_enabled, watermark_mode, watermark_text, watermark_opacity, updated_at, updated_by_user_id"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    scope_type, target_uid, target_iid, display_name, address, contact_details,
                    header_note, footer_text, logo_key, logo_w, logo_h,
                    watermark_enabled, watermark_mode, watermark_text, opacity, db().ts(now_dt), user["id"],
                ),
            )
        else:
            db().execute(
                "UPDATE branding_profiles SET display_name=?, address=?, contact_details=?, "
                "header_note=?, footer_text=?, logo_storage_key=?, logo_width=?, logo_height=?, "
                "watermark_enabled=?, watermark_mode=?, watermark_text=?, watermark_opacity=?, "
                "updated_at=?, updated_by_user_id=? WHERE id=?",
                (
                    display_name, address, contact_details, header_note, footer_text,
                    logo_key, logo_w, logo_h, watermark_enabled, watermark_mode,
                    watermark_text, opacity, db().ts(now_dt), user["id"], existing["id"],
                ),
            )
        record_audit_event(
            action="branding.updated",
            target_type="branding_profile",
            target_id=target_iid if scope_type == "institute" else target_uid,
            actor_user_id=user["id"],
            institute_id=target_iid,
            metadata={"scope_type": scope_type, "has_logo": bool(logo_key), "watermark_mode": watermark_mode},
            connection=db(),
        )
    return get_branding_profile(user_id=target_uid, institute_id=target_iid)


def resolve_paper_branding_snapshot(user, *, institute_id: int | None = None) -> dict:
    """Resolve branding snapshot for a newly generated paper.

    Free accounts and expired Premium/Institute memberships always receive
    default ITONIX Test Studio branding on new papers.
    """
    ent = get_entitlement_status(user, institute_id=institute_id)
    if not ent.get("has_custom_branding"):
        return {"is_custom": False}

    profile = None
    if ent["mode"] == "institute" and institute_id is not None:
        profile = get_branding_profile(institute_id=institute_id)
    elif ent["mode"] == "premium_teacher":
        profile = get_branding_profile(user_id=user["id"])

    if not profile:
        return {"is_custom": False}
    return {
        "is_custom": True,
        "scope_type": profile["scope_type"],
        "display_name": profile["display_name"],
        "address": profile["address"],
        "contact_details": profile["contact_details"],
        "header_note": profile["header_note"],
        "footer_text": profile["footer_text"],
        "logo_storage_key": profile["logo_storage_key"],
        "logo_width": profile["logo_width"],
        "logo_height": profile["logo_height"],
        "watermark_enabled": bool(profile["watermark_enabled"]),
        "watermark_mode": profile["watermark_mode"],
        "watermark_text": profile["watermark_text"],
        "watermark_opacity": float(profile["watermark_opacity"]),
    }

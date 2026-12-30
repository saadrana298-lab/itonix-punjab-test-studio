"""Decode only supported raster formats. Never auto-detect vector or document loaders."""
import pyvips


def decode_raster(data: bytes, *, logo=False):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        load = pyvips.Image.pngload_buffer
    elif data.startswith(b"\xff\xd8\xff"):
        load = pyvips.Image.jpegload_buffer
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        load = pyvips.Image.webpload_buffer
    else:
        raise ValueError("Only raster PNG, JPEG, or WebP images are allowed.")
    try:
        image = load(data, fail_on="warning", access="sequential")
        w, h = image.width, image.height
        if logo and not 16 <= min(w, h) <= max(w, h) <= 2048:
            raise ValueError("Logo dimensions must be between 16x16 and 2048x2048 pixels.")
        if max(w, h) > 8192 or w*h > 16_777_216 or image.bands > 4:
            raise ValueError("Image exceeds allowed dimensions.")
        if logo:
            return image.copy_memory()
        image.avg()  # Force decoding before accepting a receipt.
    except pyvips.Error as exc:
        raise ValueError("Image is corrupted or unreadable.") from exc

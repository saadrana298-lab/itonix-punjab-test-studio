"""Tests for raster logo sanitization and payment receipt validation."""

from base64 import b64decode

import pytest
import pymupdf

from punjab_test_studio.web.branding import sanitize_logo_bytes
from punjab_test_studio.web.receipts import validate_receipt_bytes


# Independent, synthetic 32x32 fixtures. JPEG and PNG carry private metadata.
SAMPLES = {
    "PNG": b64decode("iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAAGnRFWHRDb21tZW50AHNlbnNpdGl2ZS1tZXRhZGF0YcYoaowAAAASdEVYdEF1dGhvcgB0ZXN0LWF1dGhvcsbtrbgAAAA7SURBVHic7dFBEQAwCMTAoxoqthKRVQnhwy8r4JgJdV9n01ldjwcG/AEyETIRMhEyETIRMhEyETJRyAeoQwGUYR4LIQAAAABJRU5ErkJggg=="),
    "JPEG": b64decode("/9j/4AAQSkZJRgABAQAAAQABAAD/4QA+RXhpZgAATU0AKgAAAAgAAQEOAAIAAAAbAAAAGgAAAABzZW5zaXRpdmUtZXhpZi1kZXNjcmlwdGlvbgAA/9sAQwAIBgYHBgUIBwcHCQkICgwUDQwLCwwZEhMPFB0aHx4dGhwcICQuJyAiLCMcHCg3KSwwMTQ0NB8nOT04MjwuMzQy/9sAQwEJCQkMCwwYDQ0YMiEcITIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIy/8AAEQgAIAAgAwEiAAIRAQMRAf/EABUAAQEAAAAAAAAAAAAAAAAAAAAF/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/EABUBAQEAAAAAAAAAAAAAAAAAAAAG/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8AhALNGAAAAAAP/9k="),
    "WEBP": b64decode("UklGRkoAAABXRUJQVlA4ID4AAABwAwCdASogACAAPm00lUekIyIhKAgAgA2JZQDMSoB+AABBlBAA/uwmX/+cSx1O70g//nYPZd+9VDjwQAAAAA=="),
    "GIF": b64decode("R0lGODdhIAAgAIEAABR4yAAAAAAAAAAAACwAAAAAIAAgAEAINQABCBxIsKDBgwgTKlzIsKHDhxAjSpxIsaLFixgzatzIsaPHjyBDihxJsqTJkyhTqlzJUmRAADs="),
}


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_valid_raster_logo_and_receipt(fmt):
    data = SAMPLES[fmt]

    sanitized = sanitize_logo_bytes(data)
    assert sanitized["width"] == 32
    assert sanitized["height"] == 32
    assert sanitized["bytes"].startswith(b"\x89PNG\r\n\x1a\n")
    assert pymupdf.Pixmap(sanitized["bytes"]).width == 32

    receipt = validate_receipt_bytes(data, f"receipt.{fmt.lower()}")
    assert receipt["size_bytes"] == len(data)
    assert receipt["ext"] == {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}[fmt]


@pytest.mark.parametrize(
    "payload",
    [
        SAMPLES["PNG"][:20],
        SAMPLES["JPEG"][:20],
        SAMPLES["WEBP"][:20],
        b"\x89PNG\r\n\x1a\nnot-a-real-png",
        b"\xff\xd8\xffnot-a-real-jpeg",
        b"RIFF\x00\x00\x00\x00WEBPcorrupt",
    ],
)
def test_corrupt_or_truncated_payloads_rejected(payload):
    with pytest.raises(ValueError):
        sanitize_logo_bytes(payload)
    with pytest.raises(ValueError):
        validate_receipt_bytes(payload, "corrupt.bin")


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
        b"<html><body>not an image</body></html>",
        SAMPLES["GIF"],
    ],
)
def test_disallowed_types_rejected(payload):
    with pytest.raises(ValueError):
        sanitize_logo_bytes(payload)
    with pytest.raises(ValueError):
        validate_receipt_bytes(payload, "disallowed.dat")


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_sanitized_logo_removes_metadata(fmt):
    raw = SAMPLES[fmt]
    assert b"sensitive-" in raw
    output = sanitize_logo_bytes(raw)["bytes"]
    for marker in (b"sensitive-", b"test-author", b"eXIf", b"tEXt", b"iTXt", b"zTXt"):
        assert marker not in output

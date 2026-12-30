import re

_WM_RE = re.compile(
    rb"/Artifact\s*<<[^<>]*/Subtype\s*/Watermark\b[^<>]*>>\s*"
    rb"BDC\b(?:(?!\b(?:BDC|BMC|EMC)\b).)*\bEMC\b",
    re.S,
)


def missing_pages(samples: dict[int, bytes]) -> list[int]:
    """Return sorted page numbers whose content stream is blank or watermark-only."""
    return sorted(p for p, s in samples.items() if not _WM_RE.sub(b"", s).strip())

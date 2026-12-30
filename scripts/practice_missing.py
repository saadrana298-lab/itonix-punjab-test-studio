def _hits(ev, missing):
    if not ev:
        return False
    pages = missing.get(ev.get("sha256"))
    if not pages:
        return False
    pdf = ev.get("pdf")
    if isinstance(pdf, int):
        return pdf in pages
    return any(p in pages for p in range(pdf[0], pdf[1] + 1))


def affected(rows, missing):
    return [r["id"] for r in rows if _hits(r.get("en"), missing) or _hits(r.get("urdu"), missing)]

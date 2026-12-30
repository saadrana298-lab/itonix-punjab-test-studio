HEX = frozenset("0123456789abcdef")


def _pos_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def _ok_doc(d):
    if not isinstance(d, dict):
        return False
    sha, pdf, pages = d.get("sha256"), d.get("pdf"), d.get("pages")
    return (
        isinstance(sha, str) and len(sha) == 64 and set(sha) <= HEX
        and _pos_int(pdf) and _pos_int(pages) and pdf <= pages
    )


def holds(rows):
    items = list(rows)
    counts = {}
    for r in items:
        rid = r.get("id") if isinstance(r, dict) else None
        if isinstance(rid, str) and rid.strip():
            counts[rid] = counts.get(rid, 0) + 1
    bad, seen = [], set()
    for i, r in enumerate(items):
        rid = r.get("id") if isinstance(r, dict) else None
        ok_id = isinstance(rid, str) and bool(rid.strip())
        flags = isinstance(r, dict) and all(r.get(k) is True for k in ("reviewed", "current", "in_scope"))
        if not (ok_id and counts[rid] == 1 and flags and _ok_doc(r.get("en")) and _ok_doc(r.get("urdu"))):
            if not ok_id:
                bad.append(rid if isinstance(rid, str) else f"<invalid-id:{i}>")
            elif rid not in seen:
                seen.add(rid)
                bad.append(rid)
    return bad

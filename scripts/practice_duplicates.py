import unicodedata


def _norm(value) -> str:
    text = "" if value is None else str(value)
    return " ".join(unicodedata.normalize("NFC", text).split())


def audit(rows) -> list:
    items = list(rows)
    groups: dict[tuple, list[int]] = {}
    for idx, row in enumerate(items):
        subject = _norm(row.get("subject"))
        for lang in ("en", "urdu"):
            block = row.get(lang) or {}
            prompt = _norm(block.get("question"))
            if prompt:
                opts = tuple(_norm(o) for o in (block.get("options") or ()))
                groups.setdefault((subject, lang, prompt, opts), []).append(idx)
    dups = {i for idxs in groups.values() if len(idxs) > 1 for i in idxs}
    seen, out = set(), []
    for idx, row in enumerate(items):
        if idx in dups and row["id"] not in seen:
            seen.add(row["id"])
            out.append(row["id"])
    return out

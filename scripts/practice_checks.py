def check(rows):
    seen = set()
    errors = []
    for row in rows:
        rid = row.get("id")
        if rid in seen:
            errors.append((rid, "duplicate id"))
        else:
            seen.add(rid)
        indices = {}
        for lang in ("en", "urdu"):
            blk = row.get(lang) or {}
            q = blk.get("question")
            a = blk.get("answer")
            if not isinstance(q, str) or not q.strip():
                errors.append((rid, f"missing {lang} question"))
            if not isinstance(a, str) or not a.strip():
                errors.append((rid, f"missing {lang} answer"))
            if row.get("kind") == "mcq":
                raw = blk.get("options") or []
                opts = [o.strip() for o in raw if isinstance(o, str) and o.strip()]
                ans = a.strip() if isinstance(a, str) else ""
                if len(raw) != 4 or len(opts) != 4 or len(set(opts)) != 4:
                    errors.append((rid, f"{lang} mcq options"))
                elif ans not in opts:
                    errors.append((rid, f"{lang} mcq answer not in options"))
                else:
                    indices[lang] = opts.index(ans)
        if len(indices) == 2 and indices["en"] != indices["urdu"]:
            errors.append((rid, "mcq key index mismatch"))
    return errors

def coverage(records, missing):
    """Map affected record IDs to sorted unavailable page numbers."""
    result = {}
    for record in records:
        hit = sorted(set(record["pages"]) & missing)
        if hit:
            result[record["id"]] = hit
    return result

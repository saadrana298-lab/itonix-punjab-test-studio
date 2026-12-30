import hashlib
import json


def mismatches(bank, evidence):
    ev_by_id = {}
    for row in evidence:
        eid = row["id"]
        if eid in ev_by_id:
            raise ValueError(f"Duplicate evidence id: {eid}")
        ev_by_id[eid] = row
    out = []
    for row in bank:
        bid = row["id"]
        digest = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
        if bid not in ev_by_id or ev_by_id[bid].get("content_hash") != digest:
            out.append(bid)
    return out

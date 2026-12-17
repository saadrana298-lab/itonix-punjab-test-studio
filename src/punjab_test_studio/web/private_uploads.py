"""Private production uploads. Reads stay behind the existing receipt and logo routes."""
import os

from .database import db


def put_private(key: str, data: bytes, mime: str) -> str:
    if os.environ.get("BLOB_READ_WRITE_TOKEN"):
        from vercel.blob import sync as blob
        return blob.put_blob(key, data, access="private", content_type=mime).pathname

    # In serverless environments the local filesystem is ephemeral. Persist
    # the bytes with the owning submission/profile in the same SQL transaction.
    db().execute(
        "INSERT INTO private_uploads(storage_key,body,created_at) VALUES(?,?,?)",
        (key, data, db().ts()),
    )
    return key


def get_private(key: str) -> bytes:
    # Files uploaded before Blob is connected must stay readable afterwards.
    row = db().execute("SELECT body FROM private_uploads WHERE storage_key=?", (key,)).fetchone()
    if row is not None:
        return bytes(row["body"])
    if not os.environ.get("BLOB_READ_WRITE_TOKEN"):
        raise FileNotFoundError("Private upload is unavailable.")
    from vercel.blob import sync as blob
    return blob.get_blob(key, access="private").body

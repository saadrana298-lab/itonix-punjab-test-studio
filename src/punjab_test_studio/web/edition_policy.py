"""Reviewer-approved current textbook editions; never infer approval from imports."""
import json
import re
from urllib.parse import urlparse
from .database import db
from .time_utils import utc_now

METADATA_FIELDS = ('edition', 'level', 'subject', 'medium')
CONTENT_FIELDS = ('drive_md5', 'drive_modified_at', 'size_bytes')


def _content_fingerprint(book):
    return {k: str(book[k]) if book[k] is not None else None for k in CONTENT_FIELDS}


def edition_year(edition):
    years = re.findall(r'\b(?:19|20)\d{2}\b', str(edition))
    return max(map(int, years)) if years else None


def _review_matches_metadata(book):
    try:
        approval = json.loads(book['catalogue_meta_json'] or '{}').get('current_edition_review', {})
        return (approval.get('approved') is True
                and all(approval.get(k) == book[k] for k in METADATA_FIELDS))
    except (ValueError, TypeError, AttributeError, KeyError):
        return False


def current_approval(book):
    if not _review_matches_metadata(book):
        return False
    approval = json.loads(book['catalogue_meta_json'])['current_edition_review']
    return (all(approval.get(k) == value for k, value in _content_fingerprint(book).items())
            and book['publication_status'] == 'published' and book['sync_status'] == 'active')


def approve_edition_metadata(book, updates, actor_id):
    meta = json.loads(book['catalogue_meta_json'] or '{}')
    flag = updates.get('approve_current_edition')
    if flag is None:
        return meta
    if flag not in (True, False, '1', '0'):
        raise ValueError('Current edition approval must be true or false.')
    approved = flag is True or flag == '1'
    candidate = {k: updates.get(k, book[k]) for k in METADATA_FIELDS}
    source = str(updates.get('edition_source_url') or '').strip()
    if approved:
        if not all(candidate.values()) or edition_year(candidate['edition']) is None:
            raise ValueError('Current editions require class, subject, medium and an edition containing its year.')
        if urlparse(source).scheme != 'https' or urlparse(source).hostname not in ('pectaa.edu.pk', 'pctb.punjab.gov.pk'):
            raise ValueError('Record the official PECTAA/PCTB HTTPS source used to verify this edition.')
    meta['current_edition_review'] = dict(candidate, approved=approved,
        **_content_fingerprint(book), reviewer_id=actor_id,
        source_url=source, reviewed_at=utc_now().isoformat())
    return meta


def current_book_ids(level, subject, medium, requested_edition=''):
    books = db().execute('SELECT * FROM library_books WHERE level=? AND subject=? AND medium=?',
                         (level, subject, medium)).fetchall()
    # Determine the target edition before availability filtering: a missing or
    # changed current file must never cause a fallback to an older edition.
    eligible = [b for b in books if _review_matches_metadata(b) and edition_year(b['edition'])]
    if not eligible:
        return set()
    latest = max(edition_year(b['edition']) for b in eligible)
    eligible = [b for b in eligible if edition_year(b['edition']) == latest]
    if len({b['edition'] for b in eligible}) > 1 and not requested_edition:
        raise ValueError('Several current editions share this year. Select the exact edition.')
    return {b['id'] for b in eligible if current_approval(b)
            and (not requested_edition or b['edition'] == requested_edition)}

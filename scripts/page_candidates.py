"""Offline candidate page ranker; suggests pages only and never approves."""

import math
import re
import unicodedata

_CHAR_MAP = str.maketrans({
    "ك": "ک", "ي": "ی", "ى": "ی", "ه": "ہ", "ۀ": "ہ", "ۂ": "ہ", "ۓ": "ے",
    "أ": "ا", "إ": "ا", "−": "-", "–": "-", "\u0640": "", "\u200d": "", "\u200c": " ",
    **{chr(0x0660 + i): str(i) for i in range(10)},
    **{chr(0x06F0 + i): str(i) for i in range(10)},
})
_TOKEN_RE = re.compile(r"(?<![^\W_])[+-]?\d+(?:\.\d+)?[^\W_]*|[^\W_]+")


def _normalize(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text).translate(_CHAR_MAP).casefold()
    return "".join(ch for ch in folded if unicodedata.category(ch) != "Mn")


_STOPWORDS = frozenset(_TOKEN_RE.findall(_normalize(
    "a an and are as at be been being by can could did do does for from had has "
    "have he her here hers him his how i if in into is it its may might more most "
    "must my no nor not of on or our ours shall she should so some such than that "
    "the their theirs them then there these they this those through to too under "
    "up very was we were what when where which while who whom why will with would "
    "you your yours solve simplify calculate evaluate find question answer "
    "کا کے کی کو میں سے پر اور ہے ہیں تھا تھے تھی تھیں ہو ہوا ہوئے ہوئی کیا کس "
    "کون کب کہاں کیوں کیسے یہ وہ اس ان ہم تم آپ بھی تو ہی نہ نہیں یا لیکن مگر "
    "اگر جو جس جن تک لیے لئے کر"
)))


def _terms(text: str) -> set[str]:
    return {tok for tok in _TOKEN_RE.findall(_normalize(text)) if tok not in _STOPWORDS}


def _usable_page(text: str) -> bool:
    """Exclude corrupted OCR and known viewer error payloads before scoring."""
    if not text or not text.strip() or "\x00" in text:
        return False
    if text.count("\ufffd") > len(text) / 100:
        return False
    return not text.lstrip().casefold().startswith(
        ("<!doctype html", "<html", "}catch(e){_._dumpexception")
    )


def rank(query: str, pages: dict[int, str], limit: int = 3) -> list[tuple[int, float]]:
    if not query or not pages or limit <= 0:
        return []
    q_terms = _terms(query)
    if len(q_terms) < 2:
        return []
    page_terms = {page: _terms(text) for page, text in pages.items() if _usable_page(text)}
    n_pages = len(page_terms)
    idf = {
        term: math.log((n_pages + 1) / (sum(term in pts for pts in page_terms.values()) + 1)) + 1.0
        for term in q_terms
    }
    total = math.fsum(idf.values())
    scored = [
        (page, math.fsum(idf[t] for t in matched) / total)
        for page, pts in page_terms.items()
        if len(matched := (q_terms & pts)) >= 2
        and any(sum(c.isalpha() for c in term) >= 2 for term in matched)
    ]
    scored.sort(key=lambda item: (-item[1], item[0]))
    return scored[:limit]

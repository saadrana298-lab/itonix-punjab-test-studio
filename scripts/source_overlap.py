"""Count distinct meaningful question and answer terms present in a page."""

from scripts.page_candidates import _terms

_GENERIC = frozenset({
    "define", "explain", "describe", "write", "name", "state", "list",
    "choose", "select", "correct", "option", "following", "statement",
    "بتائیں", "لکھیں", "بیان", "وضاحت", "تعریف", "مندرجہ", "ذیل", "درست", "جواب", "سوال",
})


def _meaningful(text: str) -> set[str]:
    return {
        t for t in _terms(text)
        if t not in _GENERIC and sum(ch.isalpha() for ch in t) >= 3
    }


def score(question: str, answer: str, text: str) -> tuple[int, int]:
    page = _meaningful(text)
    return len(_meaningful(question) & page), len(_meaningful(answer) & page)

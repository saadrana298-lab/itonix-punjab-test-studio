"""Pure-stdlib offline evidence review helper (docs/PHASE2_QA.md).

Returns review/hold flags only and never performs automated verification.
Paired translations inside one record are evaluated together as a single record.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any
import unicodedata

FLAG_MISSING_EVIDENCE = "missing_evidence"
FLAG_NEAR_DUPLICATE = "near_duplicate"
FLAG_URDU_VARIANT = "urdu_diacritic_or_joiner_variant"
FLAG_TRANSLATION_CLAIM = "translation_claim_mismatch"
FLAG_INVALID_MCQ = "invalid_mcq_answer"
FLAG_UNIT_MISMATCH = "unit_mismatch"
FLAG_SCOPE_MISMATCH = "scope_mismatch"

ALL_FLAGS = (
    FLAG_MISSING_EVIDENCE,
    FLAG_SCOPE_MISMATCH,
    FLAG_INVALID_MCQ,
    FLAG_UNIT_MISMATCH,
    FLAG_TRANSLATION_CLAIM,
    FLAG_URDU_VARIANT,
    FLAG_NEAR_DUPLICATE,
)

_CHAR_MAP = str.maketrans(
    {
        "۰": "0",
        "۱": "1",
        "۲": "2",
        "۳": "3",
        "۴": "4",
        "۵": "5",
        "۶": "6",
        "۷": "7",
        "۸": "8",
        "۹": "9",
        "٠": "0",
        "١": "1",
        "٢": "2",
        "٣": "3",
        "٤": "4",
        "٥": "5",
        "٦": "6",
        "٧": "7",
        "٨": "8",
        "٩": "9",
        "٫": ".",
        "−": "-",
        "–": "-",
        "×": "*",
        "·": "*",
        "÷": "/",
    }
)

_SUPERSCRIPTS = {
    "\u2070": "0",
    "\u00b9": "1",
    "\u00b2": "2",
    "\u00b3": "3",
    "\u2074": "4",
    "\u2075": "5",
    "\u2076": "6",
    "\u2077": "7",
    "\u2078": "8",
    "\u2079": "9",
    "\u207a": "+",
    "\u207b": "-",
}
_SUPERSCRIPT_RE = re.compile(
    r"[\u2070\u00b9\u00b2\u00b3\u2074-\u2079\u207a\u207b]+"
)

# Strip optional Arabic/Urdu harakat, tatweel, and zero-width joiners/marks
# AFTER NFC normalization so precomposed letters (آ, ؤ, ئ, ۂ) stay intact.
_URDU_DIACRITICS_AND_JOINERS_RE = re.compile(
    r"[\u0610-\u061a\u0640\u064b-\u065f\u0670\u06d6-\u06ed\u200b-\u200f\ufeff]"
)

_UNIT_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("m/s^2", ("m/s^2", "m s^-2", "m*s^-2", "میٹر فی مربع سیکنڈ")),
    ("cm/s^2", ("cm/s^2", "cm s^-2", "cm*s^-2", "سینٹی میٹر فی مربع سیکنڈ")),
    ("m/s", ("m/s", "m s^-1", "m*s^-1", "میٹر فی سیکنڈ")),
    ("cm/s", ("cm/s", "cm s^-1", "cm*s^-1", "سینٹی میٹر فی سیکنڈ")),
    ("km/h", ("km/h", "km/hr", "km h^-1", "km*h^-1", "کلومیٹر فی گھنٹہ")),
    ("km/s", ("km/s", "km s^-1", "km*s^-1", "کلومیٹر فی سیکنڈ")),
    ("degC", ("°C", "degC", "ڈگری سینٹی گریڈ", "سینٹی گریڈ")),
    ("degF", ("°F", "degF")),
    ("K", ("K", "kelvin", "kelvins", "کیلون")),
    ("kg", ("kg", "kilogram", "kilograms", "کلوگرام", "کلو گرام")),
    ("mg", ("mg", "ملی گرام")),
    ("g", ("g", "gram", "grams", "گرام")),
    ("km", ("km", "kilometer", "kilometers", "kilometre", "kilometres", "کلومیٹر", "کلو میٹر")),
    ("cm", ("cm", "centimeter", "centimeters", "centimetre", "centimetres", "سینٹی میٹر")),
    ("mm", ("mm", "millimeter", "millimeters", "millimetre", "millimetres", "ملی میٹر")),
    ("m", ("m", "meter", "meters", "metre", "metres", "میٹر")),
    ("cm^2", ("cm^2", "مربع سینٹی میٹر")),
    ("cm^3", ("cm^3", "مکعب سینٹی میٹر")),
    ("dm^3", ("dm^3",)),
    ("km^2", ("km^2", "مربع کلومیٹر")),
    ("m^2", ("m^2", "مربع میٹر")),
    ("m^3", ("m^3", "مکعب میٹر")),
    ("mL", ("mL", "ml", "ملی لٹر", "ملی لیٹر")),
    ("L", ("L", "liter", "liters", "litre", "litres", "لٹر", "لیٹر")),
    ("ms", ("ms", "millisecond", "milliseconds", "ملی سیکنڈ")),
    ("s", ("s", "sec", "second", "seconds", "سیکنڈ")),
    ("min", ("min", "minute", "minutes", "منٹ")),
    ("h", ("h", "hr", "hrs", "hour", "hours", "گھنٹہ", "گھنٹے")),
    ("kN", ("kN", "کلونیوٹن", "کلو نیوٹن")),
    ("N", ("N", "newton", "newtons", "نیوٹن")),
    ("kJ", ("kJ", "کلوجول", "کلو جول")),
    ("MJ", ("MJ",)),
    ("eV", ("eV",)),
    ("J", ("J", "joule", "joules", "جول")),
    ("kW", ("kW", "کلوواٹ", "کلو واٹ")),
    ("MW", ("MW",)),
    ("W", ("W", "watt", "watts", "واٹ")),
    ("kPa", ("kPa", "کلوپاسکل")),
    ("Pa", ("Pa", "pascal", "pascals", "پاسکل")),
    ("atm", ("atm",)),
    ("mA", ("mA",)),
    ("A", ("A", "ampere", "amperes", "ایمپیئر")),
    ("mV", ("mV",)),
    ("kV", ("kV",)),
    ("V", ("V", "volt", "volts", "وولٹ")),
    ("kohm", ("kohm", "kΩ")),
    ("ohm", ("ohm", "ohms", "Ω", "اوہم")),
    ("C", ("C", "coulomb", "coulombs", "کولمب")),
    ("MHz", ("MHz",)),
    ("kHz", ("kHz",)),
    ("Hz", ("Hz", "hertz", "ہرٹز")),
    ("mol", ("mol", "mole", "moles", "مول")),
)
_UNIT_ALIASES: dict[str, str] = {
    alias: canon for canon, aliases in _UNIT_GROUPS for alias in aliases
}

_SINGLE_ASCII_UNITS = {"m", "s", "g", "h", "N", "J", "W", "V", "A", "C", "K", "L"}
_SORTED_ALL_UNITS = sorted(_UNIT_ALIASES, key=len, reverse=True)
_SORTED_MULTI_UNITS = [u for u in _SORTED_ALL_UNITS if u not in _SINGLE_ASCII_UNITS]
_ALL_UNIT_ALT = "|".join(re.escape(u) for u in _SORTED_ALL_UNITS)
_MULTI_UNIT_ALT = "|".join(re.escape(u) for u in _SORTED_MULTI_UNITS)
_SINGLE_UNIT_ALT = "|".join(re.escape(u) for u in sorted(_SINGLE_ASCII_UNITS))

_UNIT_RIGHT_BOUNDARY = r"(?=$|[\s,.;:?!،؛۔؟)\]\}])"
_NUM_EXPR = (
    r"(?:(?<![a-zA-Z0-9_\u0600-\u06ff)])[+-])?"
    r"\d+(?:\.\d+)?(?:\*10\^[+-]?\d+|\^[+-]?\d+)?"
)
_QUANTITY_RE = re.compile(
    rf"(?P<num>{_NUM_EXPR})"
    rf"(?:(?:\s+(?P<u1>{_SINGLE_UNIT_ALT}))|(?:\s*(?P<u2>{_MULTI_UNIT_ALT})))"
    rf"{_UNIT_RIGHT_BOUNDARY}"
)
_TARGET_UNIT_EN_RE = re.compile(
    rf"\b(?:in|into|to)\s+(?P<unit>{_ALL_UNIT_ALT}){_UNIT_RIGHT_BOUNDARY}"
)
_TARGET_UNIT_UR_RE = re.compile(
    rf"(?P<unit>{_MULTI_UNIT_ALT})\s+میں{_UNIT_RIGHT_BOUNDARY}"
)
_PAREN_UNIT_RE = re.compile(rf"\((?P<unit>{_ALL_UNIT_ALT})\)")
_IS_UNIT_RE = re.compile(
    rf"\b(?:is|are)\s+(?:the\s+)?(?P<unit>{_ALL_UNIT_ALT}){_UNIT_RIGHT_BOUNDARY}"
)
_MULTI_UNIT_MENTION_RE = re.compile(
    rf"(?<![a-zA-Z0-9_\u0600-\u06ff^/])(?P<unit>{_MULTI_UNIT_ALT}){_UNIT_RIGHT_BOUNDARY}"
)

_MATH_TOKEN_RE = re.compile(
    r"\([+-]?\s*\d+(?:\.\d+)?\)\^[+-]?(?:\d+|[a-zA-Z])"
    r"|\([a-zA-Z]\s*[+-]\s*[a-zA-Z]\)(?:\^[+-]?(?:\d+|[a-zA-Z]))?"
    r"|(?:(?<![a-zA-Z0-9_\u0600-\u06ff])[+-]\s*|\s+[+-]\s+)?[a-zA-Z]\^[+-]?(?:\d+|[a-zA-Z])"
    r"|(?<![a-zA-Z0-9_\u0600-\u06ff])[a-zA-Z]\s*[+-]\s*(?:\d+(?:\.\d+)?|[a-zA-Z])(?![a-zA-Z0-9_\u0600-\u06ff^])"
    r"|(?:(?<![a-zA-Z0-9_\u0600-\u06ff])[+-]\s*)?\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?|\*10\^[+-]?\d+|\^[+-]?\d+|[a-zA-Z]\b)?"
)

_EXCLUDED_SCOPE_MARKERS = {
    "excluded",
    "out_of_scope",
    "out-of-scope",
    "out of scope",
    "removed",
    "omitted",
    "non-syllabus",
    "non_syllabus",
    "old_edition",
    "rejected-old-edition",
    "rejected",
}

_CONVERSION_RE = re.compile(
    r"\b(?:convert|conversion|express)\b|تحویل|تبدیل",
    re.IGNORECASE,
)
_ASKING_FOR_UNIT_RE = re.compile(r"\bunit\s+of\b|اکائی", re.IGNORECASE)

_QUALIFIER_PATTERNS: tuple[tuple[str, re.Pattern[str], re.Pattern[str]], ...] = (
    ("always", re.compile(r"\balways\b", re.IGNORECASE), re.compile(r"(?<!\S)ہمیشہ(?!\S)")),
    ("never", re.compile(r"\bnever\b", re.IGNORECASE), re.compile(r"کبھی\s+نہیں")),
    ("only", re.compile(r"\bonly\b", re.IGNORECASE), re.compile(r"(?<!\S)صرف(?!\S)")),
    (
        "condition",
        re.compile(r"\b(?:provided\s+that|unless)\b", re.IGNORECASE),
        re.compile(r"(?<!\S)(?:بشرطیکہ|ماسوائے)(?!\S)"),
    ),
)


@dataclass(frozen=True)
class _Variant:
    lang: str
    prompt: str
    options: tuple[str, ...] | None
    answer: str | None
    claims: tuple[str, ...]


def _expand_superscripts(match: re.Match[str]) -> str:
    converted = "".join(_SUPERSCRIPTS[ch] for ch in match.group(0))
    return f"^{converted}"


def _prepare_math_and_chars(text: str) -> str:
    s = unicodedata.normalize("NFC", text)
    s = _URDU_DIACRITICS_AND_JOINERS_RE.sub("", s)
    s = s.translate(_CHAR_MAP)
    s = _SUPERSCRIPT_RE.sub(_expand_superscripts, s)
    s = re.sub(r"\^\^+([+-]?\d+)", r"^\1", s)
    s = re.sub(r"\s*\^\s*\{\s*([+-]?\d+|[a-zA-Z])\s*\}", r"^\1", s)
    s = re.sub(r"\s*\^\s*\(\s*([+-]?\d+|[a-zA-Z])\s*\)", r"^\1", s)
    s = re.sub(r"\s*\^\s*([+-]?\d+|[a-zA-Z])", r"^\1", s)
    s = re.sub(r"(\d)\s*\*\s*(10\^[+-]?\d+)", r"\1*\2", s)
    return re.sub(r"\s+", " ", s).strip()


def normalize_text(text: str) -> str:
    """Normalize text for comparison while preserving signs, exponents, and Urdu base letters."""
    s = _prepare_math_and_chars(text)
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)
    s = re.sub(r"[?؟!,،;؛:\"'۔]+", " ", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def has_urdu_orthography_diff(text_a: str, text_b: str) -> bool:
    """Return True when two texts differ solely by Urdu diacritics or joiners."""
    a_surface = " ".join(unicodedata.normalize("NFC", text_a).split())
    b_surface = " ".join(unicodedata.normalize("NFC", text_b).split())
    if not a_surface or not b_surface or a_surface == b_surface:
        return False
    a_folded = " ".join(_URDU_DIACRITICS_AND_JOINERS_RE.sub("", a_surface).split())
    b_folded = " ".join(_URDU_DIACRITICS_AND_JOINERS_RE.sub("", b_surface).split())
    return a_folded == b_folded


def canonical_unit(raw_unit: str) -> str | None:
    """Return canonical unit symbol if raw_unit is a recognized unit string."""
    prepared = _prepare_math_and_chars(raw_unit)
    if prepared in _UNIT_ALIASES:
        return _UNIT_ALIASES[prepared]
    return None


def _extract_quantities(text: str) -> list[tuple[str, str]]:
    prepared = _prepare_math_and_chars(text)
    results: list[tuple[str, str]] = []
    for match in _QUANTITY_RE.finditer(prepared):
        raw_u = match.group("u1") or match.group("u2")
        if raw_u is not None:
            results.append((match.group("num"), _UNIT_ALIASES[raw_u]))
    return results


def _extract_target_unit(prompt: str) -> str | None:
    prepared = _prepare_math_and_chars(prompt)
    en_matches = list(_TARGET_UNIT_EN_RE.finditer(prepared))
    if en_matches:
        return _UNIT_ALIASES[en_matches[-1].group("unit")]
    ur_matches = list(_TARGET_UNIT_UR_RE.finditer(prepared))
    if ur_matches:
        return _UNIT_ALIASES[ur_matches[-1].group("unit")]
    return None


def _extract_passage_units(passage: str) -> set[str]:
    prepared = _prepare_math_and_chars(passage)
    units = {u for _, u in _extract_quantities(prepared)}
    for rx in (_PAREN_UNIT_RE, _IS_UNIT_RE, _MULTI_UNIT_MENTION_RE):
        for match in rx.finditer(prepared):
            units.add(_UNIT_ALIASES[match.group("unit")])
    return units


def _extract_math_tokens(text: str) -> tuple[str, ...]:
    prepared = _prepare_math_and_chars(text)
    without_units = _QUANTITY_RE.sub(lambda m: m.group("num"), prepared)
    tokens: list[str] = []
    for match in _MATH_TOKEN_RE.finditer(without_units):
        tokens.append(re.sub(r"\s+", "", match.group(0)).lower())
    return tuple(sorted(tokens))


def _sentence_count(text: str) -> int:
    s = unicodedata.normalize("NFC", text).translate(_CHAR_MAP)
    s = re.sub(r"\b(?:S\.I|e\.g|i\.e)\.", "abbr", s, flags=re.IGNORECASE)
    parts = re.split(r"(?:(?<!\d)\.(?!\d)|[?!۔؟;؛])+", s)
    return sum(
        1 for part in parts if re.search(r"[a-zA-Z0-9\u0600-\u06ff]", part)
    )


def _is_valid_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _non_empty_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _parse_options(raw_options: Any) -> tuple[tuple[str, ...] | None, bool]:
    if raw_options is None:
        return None, True
    if isinstance(raw_options, Mapping):
        vals = [
            v.strip() if isinstance(v, str) else ""
            for v in raw_options.values()
        ]
        return tuple(vals), len(vals) >= 2 and all(vals)
    if isinstance(raw_options, (list, tuple)):
        vals = [v.strip() if isinstance(v, str) else "" for v in raw_options]
        return tuple(vals), len(vals) >= 2 and all(vals)
    return (), False


def _extract_variants(
    record: Mapping[str, Any],
) -> tuple[list[_Variant], bool]:
    variants: list[_Variant] = []
    options_valid = True
    raw_translations = record.get("translations")
    if isinstance(raw_translations, Mapping) and raw_translations:
        for lang, payload in raw_translations.items():
            lang_code = str(lang).strip() or "default"
            if isinstance(payload, str):
                variants.append(
                    _Variant(lang_code, payload, None, None, ())
                )
            elif isinstance(payload, Mapping):
                prompt = _non_empty_str(
                    payload.get("prompt") or payload.get("text")
                )
                raw_opts = payload.get("options")
                opts, ok = _parse_options(raw_opts)
                if not ok:
                    options_valid = False
                ans_raw = (
                    payload.get("answer")
                    if "answer" in payload
                    else payload.get("correct_answer")
                )
                if isinstance(raw_opts, Mapping) and isinstance(ans_raw, str):
                    mapped = raw_opts.get(ans_raw.strip())
                    answer = (
                        mapped.strip()
                        if isinstance(mapped, str)
                        else ans_raw.strip()
                    )
                else:
                    answer = (
                        ans_raw.strip() if isinstance(ans_raw, str) else None
                    )
                raw_claims = payload.get("claims")
                claims = (
                    tuple(str(c).strip() for c in raw_claims if str(c).strip())
                    if isinstance(raw_claims, (list, tuple))
                    else ()
                )
                variants.append(_Variant(lang_code, prompt, opts, answer, claims))
            else:
                options_valid = False
        return variants, options_valid

    for suffix, lang_code in (("_en", "en"), ("_ur", "ur")):
        p_val = record.get(f"prompt{suffix}")
        if isinstance(p_val, str) and p_val.strip():
            opts, ok = _parse_options(
                record.get(f"options{suffix}", record.get("options"))
            )
            if not ok:
                options_valid = False
            ans_val = record.get(f"answer{suffix}", record.get("answer"))
            ans = ans_val.strip() if isinstance(ans_val, str) else None
            variants.append(_Variant(lang_code, p_val, opts, ans, ()))

    if variants:
        return variants, options_valid

    prompt = _non_empty_str(record.get("prompt") or record.get("text"))
    raw_opts = record.get("options")
    opts, ok = _parse_options(raw_opts)
    if not ok:
        options_valid = False
    ans_raw = (
        record.get("answer")
        if "answer" in record
        else record.get("correct_answer")
    )
    if isinstance(raw_opts, Mapping) and isinstance(ans_raw, str):
        mapped = raw_opts.get(ans_raw.strip())
        answer = mapped.strip() if isinstance(mapped, str) else ans_raw.strip()
    else:
        answer = ans_raw.strip() if isinstance(ans_raw, str) else None
    raw_claims = record.get("claims")
    claims = (
        tuple(str(c).strip() for c in raw_claims if str(c).strip())
        if isinstance(raw_claims, (list, tuple))
        else ()
    )
    variants.append(_Variant("default", prompt, opts, answer, claims))
    return variants, options_valid


def _page_bounds(spec: Any) -> tuple[int, int] | None:
    if _is_valid_int(spec) and spec > 0:
        return (1, spec)
    if (
        isinstance(spec, (list, tuple))
        and len(spec) == 2
        and _is_valid_int(spec[0])
        and _is_valid_int(spec[1])
    ):
        return (spec[0], spec[1])
    return None


def _check_evidence_and_scope(
    record: Mapping[str, Any],
    editions: Mapping[str, Mapping[str, Any]] | None,
    flags: set[str],
) -> tuple[str, Mapping[str, Any]]:
    stable_id = _non_empty_str(record.get("id") or record.get("stable_id"))
    evidence = record.get("evidence")
    if not isinstance(evidence, Mapping):
        flags.add(FLAG_MISSING_EVIDENCE)
        return "", {}

    rec_subject = _non_empty_str(record.get("subject"))
    ev_subject = _non_empty_str(evidence.get("subject"))
    subject = ev_subject or rec_subject

    rec_edition = _non_empty_str(record.get("edition"))
    ev_edition = _non_empty_str(evidence.get("edition"))
    edition = ev_edition or rec_edition

    rec_scope = _non_empty_str(record.get("scope"))
    ev_scope = _non_empty_str(evidence.get("scope"))
    scope = ev_scope or rec_scope

    printed_page = evidence.get("printed_page")
    pdf_page = evidence.get("pdf_page")
    passage = _non_empty_str(
        evidence.get("passage")
        or evidence.get("quote")
        or evidence.get("excerpt")
        or evidence.get("text")
    )

    if (
        not stable_id
        or not subject
        or not edition
        or not scope
        or not passage
        or not _is_valid_int(printed_page)
        or not _is_valid_int(pdf_page)
    ):
        flags.add(FLAG_MISSING_EVIDENCE)

    if rec_subject and ev_subject and rec_subject.casefold() != ev_subject.casefold():
        flags.add(FLAG_SCOPE_MISMATCH)
    if rec_edition and ev_edition and rec_edition.casefold() != ev_edition.casefold():
        flags.add(FLAG_SCOPE_MISMATCH)
    if rec_scope and ev_scope and rec_scope.casefold() != ev_scope.casefold():
        flags.add(FLAG_SCOPE_MISMATCH)

    for s_val in (scope, rec_scope, ev_scope, edition):
        low = s_val.casefold()
        if low in _EXCLUDED_SCOPE_MARKERS or low.startswith(
            ("excluded:", "out_of_scope:", "out-of-scope:")
        ):
            flags.add(FLAG_SCOPE_MISMATCH)

    if (
        record.get("in_syllabus") is False
        or evidence.get("in_syllabus") is False
        or record.get("excluded") is True
        or evidence.get("excluded") is True
    ):
        flags.add(FLAG_SCOPE_MISMATCH)

    if _is_valid_int(printed_page) and printed_page <= 0:
        flags.add(FLAG_SCOPE_MISMATCH)
    if _is_valid_int(pdf_page) and pdf_page <= 0:
        flags.add(FLAG_SCOPE_MISMATCH)

    for page_val, max_key, range_key in (
        (printed_page, "max_printed_page", "printed_page_range"),
        (pdf_page, "max_pdf_page", "pdf_page_range"),
    ):
        if _is_valid_int(page_val):
            bounds = _page_bounds(
                evidence.get(range_key)
                or record.get(range_key)
                or evidence.get(max_key)
                or record.get(max_key)
            )
            if bounds is not None and not (bounds[0] <= page_val <= bounds[1]):
                flags.add(FLAG_SCOPE_MISMATCH)

    if editions is not None and edition:
        ed_meta = editions.get(edition)
        if ed_meta is None:
            flags.add(FLAG_SCOPE_MISMATCH)
        else:
            status = _non_empty_str(ed_meta.get("status")).casefold()
            if status in _EXCLUDED_SCOPE_MARKERS:
                flags.add(FLAG_SCOPE_MISMATCH)
            ed_subj = _non_empty_str(ed_meta.get("subject"))
            if ed_subj and subject and ed_subj.casefold() != subject.casefold():
                flags.add(FLAG_SCOPE_MISMATCH)
            for page_val, p_key, excl_key in (
                (printed_page, "printed_pages", "excluded_printed_pages"),
                (pdf_page, "pdf_pages", "excluded_pdf_pages"),
            ):
                if _is_valid_int(page_val):
                    bounds = _page_bounds(ed_meta.get(p_key))
                    if bounds is not None and not (
                        bounds[0] <= page_val <= bounds[1]
                    ):
                        flags.add(FLAG_SCOPE_MISMATCH)
                    excl_pages = ed_meta.get(excl_key)
                    if isinstance(excl_pages, (set, list, tuple)) and page_val in excl_pages:
                        flags.add(FLAG_SCOPE_MISMATCH)
            excl_scopes = ed_meta.get("excluded_scopes")
            if isinstance(excl_scopes, (set, list, tuple)) and scope:
                if any(
                    str(item).strip().casefold() == scope.casefold()
                    for item in excl_scopes
                ):
                    flags.add(FLAG_SCOPE_MISMATCH)
            allow_scopes = ed_meta.get("allowed_scopes")
            if isinstance(allow_scopes, (set, list, tuple)) and scope:
                if not any(
                    str(item).strip().casefold() == scope.casefold()
                    for item in allow_scopes
                ):
                    flags.add(FLAG_SCOPE_MISMATCH)

    return passage, evidence


def _check_mcq(
    record: Mapping[str, Any],
    variants: Sequence[_Variant],
    options_valid: bool,
    flags: set[str],
) -> None:
    kind = _non_empty_str(record.get("kind")).casefold()
    is_mcq = kind == "mcq" or any(v.options is not None for v in variants)
    if not is_mcq:
        return
    if not options_valid:
        flags.add(FLAG_INVALID_MCQ)
        return

    answer_indices: list[int] = []
    answer_math: list[tuple[str, ...]] = []
    option_counts: list[int] = []

    for variant in variants:
        if variant.options is None or len(variant.options) < 2:
            flags.add(FLAG_INVALID_MCQ)
            return
        option_counts.append(len(variant.options))

        seen_norm: list[tuple[str, str]] = []
        for opt in variant.options:
            opt_norm = normalize_text(opt)
            for prev_raw, prev_norm in seen_norm:
                if has_urdu_orthography_diff(prev_raw, opt):
                    flags.add(FLAG_URDU_VARIANT)
                    flags.add(FLAG_INVALID_MCQ)
                elif prev_norm == opt_norm:
                    flags.add(FLAG_INVALID_MCQ)
            seen_norm.append((opt, opt_norm))

        if not variant.answer:
            flags.add(FLAG_INVALID_MCQ)
            continue

        if variant.answer in variant.options:
            answer_indices.append(variant.options.index(variant.answer))
            answer_math.append(_extract_math_tokens(variant.answer))
        else:
            for opt in variant.options:
                if has_urdu_orthography_diff(opt, variant.answer):
                    flags.add(FLAG_URDU_VARIANT)
            flags.add(FLAG_INVALID_MCQ)

    if len(set(option_counts)) > 1:
        flags.add(FLAG_INVALID_MCQ)
    if len(answer_indices) == len(variants) and len(set(answer_indices)) > 1:
        flags.add(FLAG_INVALID_MCQ)
    if len(answer_math) > 1 and any(answer_math) and len(set(answer_math)) > 1:
        flags.add(FLAG_INVALID_MCQ)


def _extract_answer_units(answer: str) -> set[str]:
    direct = canonical_unit(answer)
    if direct is not None:
        return {direct}
    return {u for _, u in _extract_quantities(answer)}


def _check_units(
    record: Mapping[str, Any],
    variants: Sequence[_Variant],
    passage: str,
    evidence: Mapping[str, Any],
    flags: set[str],
) -> None:
    raw_expected = _non_empty_str(
        record.get("expected_unit") or record.get("unit")
    )
    expected_u = canonical_unit(raw_expected) if raw_expected else None
    if raw_expected and expected_u is None:
        expected_u = raw_expected

    raw_ev_unit = _non_empty_str(evidence.get("unit"))
    ev_unit = canonical_unit(raw_ev_unit) or (raw_ev_unit or None)
    if expected_u and ev_unit and expected_u != ev_unit:
        flags.add(FLAG_UNIT_MISMATCH)

    passage_by_num: dict[str, set[str]] = {}
    for num, unit in _extract_quantities(passage):
        passage_by_num.setdefault(num, set()).add(unit)
    passage_units = _extract_passage_units(passage) if passage else set()

    variant_prompt_units: list[tuple[str, ...]] = []
    variant_prompt_quants: list[tuple[tuple[str, str], ...]] = []
    variant_answer_units: list[set[str]] = []

    for variant in variants:
        if not variant.prompt.strip():
            continue
        is_conversion = bool(_CONVERSION_RE.search(variant.prompt))
        prompt_quants = _extract_quantities(variant.prompt)
        variant_prompt_units.append(tuple(sorted(u for _, u in prompt_quants)))
        variant_prompt_quants.append(tuple(sorted(prompt_quants)))

        if not is_conversion and passage_by_num:
            for num, unit in prompt_quants:
                if num in passage_by_num and unit not in passage_by_num[num]:
                    flags.add(FLAG_UNIT_MISMATCH)

        target_u = expected_u or _extract_target_unit(variant.prompt)
        if variant.answer:
            ans_units = _extract_answer_units(variant.answer)
            variant_answer_units.append(ans_units)
            if target_u:
                if not ans_units or target_u not in ans_units:
                    flags.add(FLAG_UNIT_MISMATCH)
            if not is_conversion and ev_unit and ans_units and ev_unit not in ans_units:
                flags.add(FLAG_UNIT_MISMATCH)
            if not is_conversion and passage_by_num:
                for num, unit in _extract_quantities(variant.answer):
                    if num in passage_by_num and unit not in passage_by_num[num]:
                        flags.add(FLAG_UNIT_MISMATCH)
            if (
                _ASKING_FOR_UNIT_RE.search(variant.prompt)
                and ans_units
                and passage_units
                and ans_units.isdisjoint(passage_units)
            ):
                flags.add(FLAG_UNIT_MISMATCH)

    if len(variant_prompt_units) > 1 and any(variant_prompt_units):
        if len(set(variant_prompt_units)) > 1:
            flags.add(FLAG_UNIT_MISMATCH)
        else:
            num_multisets = {
                tuple(sorted(n for n, _ in q)) for q in variant_prompt_quants
            }
            if len(num_multisets) == 1 and len(set(variant_prompt_quants)) > 1:
                flags.add(FLAG_UNIT_MISMATCH)
    if len(variant_answer_units) > 1 and any(variant_answer_units):
        first = variant_answer_units[0]
        if any(units != first for units in variant_answer_units[1:]):
            flags.add(FLAG_UNIT_MISMATCH)


def _qualifiers_in(text: str) -> set[str]:
    found: set[str] = set()
    for name, en_rx, ur_rx in _QUALIFIER_PATTERNS:
        if en_rx.search(text) or ur_rx.search(text):
            found.add(name)
    return found


def _check_translation_claims(
    variants: Sequence[_Variant],
    evidence: Mapping[str, Any],
    flags: set[str],
) -> None:
    raw_ev_claims = evidence.get("claims")
    ev_claims = (
        {normalize_text(str(c)) for c in raw_ev_claims if str(c).strip()}
        if isinstance(raw_ev_claims, (list, tuple, set))
        else None
    )

    for variant in variants:
        if ev_claims is not None and variant.claims:
            var_claims = {normalize_text(c) for c in variant.claims}
            if not var_claims.issubset(ev_claims):
                flags.add(FLAG_TRANSLATION_CLAIM)

    active = [v for v in variants if v.prompt.strip()]
    if len(active) < 2:
        return

    claim_sets = [
        frozenset(normalize_text(c) for c in v.claims)
        for v in active
        if v.claims
    ]
    if claim_sets and (
        len(claim_sets) != len(active) or len(set(claim_sets)) > 1
    ):
        flags.add(FLAG_TRANSLATION_CLAIM)

    math_sigs = {_extract_math_tokens(v.prompt) for v in active}
    if len(math_sigs) > 1:
        flags.add(FLAG_TRANSLATION_CLAIM)

    sent_counts = {_sentence_count(v.prompt) for v in active}
    if len(sent_counts) > 1:
        flags.add(FLAG_TRANSLATION_CLAIM)

    qual_sets = {frozenset(_qualifiers_in(v.prompt)) for v in active}
    if len(qual_sets) > 1:
        flags.add(FLAG_TRANSLATION_CLAIM)


def _explicit_param_sig(record: Mapping[str, Any]) -> tuple[str, ...] | None:
    params = record.get("parameters")
    if isinstance(params, Mapping):
        return tuple(
            f"{normalize_text(str(k))}={normalize_text(str(v))}"
            for k, v in sorted(params.items(), key=lambda item: str(item[0]))
        )
    if isinstance(params, (list, tuple)):
        return tuple(normalize_text(str(v)) for v in params)
    return None


def _word_tokens(text: str) -> frozenset[str]:
    norm = normalize_text(text)
    return frozenset(
        tok
        for tok in norm.split()
        if re.search(r"[a-zA-Z\u0600-\u06ff]", tok)
    )


def _compare_pair(
    rec_a: Mapping[str, Any],
    vars_a: Sequence[_Variant],
    rec_b: Mapping[str, Any],
    vars_b: Sequence[_Variant],
) -> set[str]:
    pair_flags: set[str] = set()
    subj_a = _non_empty_str(
        rec_a.get("subject")
        or (
            rec_a["evidence"].get("subject")
            if isinstance(rec_a.get("evidence"), Mapping)
            else ""
        )
    ).casefold()
    subj_b = _non_empty_str(
        rec_b.get("subject")
        or (
            rec_b["evidence"].get("subject")
            if isinstance(rec_b.get("evidence"), Mapping)
            else ""
        )
    ).casefold()
    if subj_a and subj_b and subj_a != subj_b:
        return pair_flags

    for va in vars_a:
        for vb in vars_b:
            if has_urdu_orthography_diff(va.prompt, vb.prompt):
                pair_flags.add(FLAG_URDU_VARIANT)
                pair_flags.add(FLAG_NEAR_DUPLICATE)

    obj_a = normalize_text(_non_empty_str(rec_a.get("objective")))
    obj_b = normalize_text(_non_empty_str(rec_b.get("objective")))

    explicit_a = _explicit_param_sig(rec_a)
    explicit_b = _explicit_param_sig(rec_b)
    math_a = (
        explicit_a
        if explicit_a is not None
        else (_extract_math_tokens(vars_a[0].prompt) if vars_a else ())
    )
    math_b = (
        explicit_b
        if explicit_b is not None
        else (_extract_math_tokens(vars_b[0].prompt) if vars_b else ())
    )

    if obj_a and obj_b:
        if obj_a == obj_b:
            if math_a == math_b:
                pair_flags.add(FLAG_NEAR_DUPLICATE)
            return pair_flags
        # Distinct objectives citing the same passage are kept unless prompts are identical.
        norms_a = {normalize_text(v.prompt) for v in vars_a if v.prompt.strip()}
        norms_b = {normalize_text(v.prompt) for v in vars_b if v.prompt.strip()}
        if norms_a & norms_b:
            pair_flags.add(FLAG_NEAR_DUPLICATE)
        return pair_flags

    for va in vars_a:
        if not va.prompt.strip():
            continue
        na = normalize_text(va.prompt)
        ma = _extract_math_tokens(va.prompt)
        wa = _word_tokens(va.prompt)
        for vb in vars_b:
            if not vb.prompt.strip():
                continue
            nb = normalize_text(vb.prompt)
            if na == nb:
                pair_flags.add(FLAG_NEAR_DUPLICATE)
                return pair_flags
            mb = _extract_math_tokens(vb.prompt)
            if ma != mb:
                continue
            wb = _word_tokens(vb.prompt)
            union = wa | wb
            if len(union) >= 3 and (len(wa & wb) / len(union)) >= 0.85:
                pair_flags.add(FLAG_NEAR_DUPLICATE)
                return pair_flags

    return pair_flags


def _ordered_flags(flags: set[str]) -> list[str]:
    return [flag for flag in ALL_FLAGS if flag in flags]


def review_record(
    record: Mapping[str, Any],
    *,
    editions: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[str]:
    """Return review flags for a single record (with paired translations). No verification."""
    flags: set[str] = set()
    passage, evidence = _check_evidence_and_scope(record, editions, flags)
    variants, options_valid = _extract_variants(record)
    if not any(v.prompt.strip() for v in variants):
        flags.add(FLAG_MISSING_EVIDENCE)
    _check_mcq(record, variants, options_valid, flags)
    _check_units(record, variants, passage, evidence, flags)
    _check_translation_claims(variants, evidence, flags)
    return _ordered_flags(flags)


def review_records(
    records: Sequence[Mapping[str, Any]],
    *,
    editions: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, list[str]]:
    """Review synthetic/offline records and return flags per record ID only."""
    per_index_flags: list[set[str]] = []
    per_index_variants: list[list[_Variant]] = []
    keys: list[str] = []
    seen_ids: dict[str, int] = {}
    reserved = {_non_empty_str(r.get("id") or r.get("stable_id")) for r in records}
    used: set[str] = set()

    for idx, rec in enumerate(records):
        rec_flags = set(review_record(rec, editions=editions))
        variants, _ = _extract_variants(rec)
        raw_id = _non_empty_str(rec.get("id") or rec.get("stable_id"))
        key = raw_id or f"<missing-id-{idx}>"
        if raw_id and raw_id in seen_ids:
            rec_flags.add(FLAG_NEAR_DUPLICATE)
            per_index_flags[seen_ids[raw_id]].add(FLAG_NEAR_DUPLICATE)
            key = f"{raw_id}#{idx}"
        elif raw_id:
            seen_ids[raw_id] = idx
        if key != raw_id:
            while key in reserved or key in used:
                key += "#"
        used.add(key)
        keys.append(key)
        per_index_flags.append(rec_flags)
        per_index_variants.append(variants)

    count = len(records)
    for i in range(count):
        for j in range(i + 1, count):
            shared = _compare_pair(
                records[i],
                per_index_variants[i],
                records[j],
                per_index_variants[j],
            )
            if shared:
                per_index_flags[i].update(shared)
                per_index_flags[j].update(shared)

    return {
        keys[i]: _ordered_flags(per_index_flags[i])
        for i in range(count)
    }

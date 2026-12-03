"""Loaders for the JSON data banks shipped inside the package.

The banks live in ``punjab_test_studio/data/`` as plain JSON so they
can be reviewed, diffed and extended without touching code:

  * ``syllabus.json``      — levels -> subjects -> chapter lists
  * ``question_bank.json`` — shared per-subject question bank
  * ``level_bank.json``    — per level+subject question bank; since
                             2.3.0, 25 entries are built from
                             downloaded textbooks in new-syllabus
                             editions only (Class 9 Physics/English/
                             Computer Science/Biology, Class 10
                             Chemistry, Class 11 Chemistry/English,
                             Class 12 Physics/Chemistry/Biology/
                             English, IGCSE and O Level Physics/
                             Chemistry/Biology/Computer Science plus
                             IGCSE Mathematics (Core only),
                             A Level Physics/Chemistry/Biology/
                             Computer Science/Mathematics). The
                             old-edition Class 9 Chemistry (2006)
                             and Class 9 Mathematics (General Group)
                             banks were removed in 2.2.0, and the
                             old-edition A Level Physics bank (2nd
                             ed. 2014) was replaced by the 3rd
                             edition (2020) in 2.3.0 — see the
                             README's "Book-based banks" section
                             for what is — and is not — book-based
  * ``bank_alias.json``    — level+subject keys that reuse another bank
  * ``subject_defs.json``  — definition banks that feed the procedural
                             generators for non-Maths subjects

Files are read once, at import time, and cached by the interpreter.
"""

import json
from pathlib import Path

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _load(filename):
    path = _DATA_DIR / filename
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


SYLLABUS = _load("syllabus.json")
QUESTION_BANK = _load("question_bank.json")
LEVEL_BANK = _load("level_bank.json")
BANK_ALIAS = _load("bank_alias.json")
SUBJECT_DEFS = _load("subject_defs.json")

__all__ = [
    "SYLLABUS",
    "QUESTION_BANK",
    "LEVEL_BANK",
    "BANK_ALIAS",
    "SUBJECT_DEFS",
]

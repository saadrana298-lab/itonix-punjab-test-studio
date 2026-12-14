"""ITONIX Test Studio — syllabus-faithful test paper generator.

Levels: Class 9, Class 10, Class 11, Class 12, ICS Part 1, ICS Part 2,
O Level, IGCSE and A Level. Punjab boards for the school levels;
Cambridge Assessment (CAIE) for the Cambridge levels.

The question bank is effectively unlimited: curated banks are combined
with procedural generators (fresh-number Mathematics / Statistics
problems, definition-bank questions for the other subjects), so papers
of only MCQs, only short questions or only long questions — and counts
such as 25 short + 8 long — are always filled in full.

Papers contain questions only; no answer space is left. The answer key
is produced separately.
"""

__version__ = "3.0.0rc1"

from .core import generate_paper, key_text, paper_text  # noqa: E402

__all__ = ["__version__", "generate_paper", "paper_text", "key_text"]

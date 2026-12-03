"""Curriculum catalogue: levels, boards, subjects, chapters.

Data comes from :mod:`punjab_test_studio.core.data`; this module only
answers questions about it.
"""

from .constants import CAMBRIDGE_BOARDS, LEVEL_LABELS, PUNJAB_BOARDS
from .data import SYLLABUS


def level_label(cls):
    return LEVEL_LABELS.get(cls, "Class " + str(cls))


def is_cambridge(cls):
    return cls in ("olevel", "igcse", "alevel")


def boards_for(cls):
    return list(CAMBRIDGE_BOARDS) if is_cambridge(cls) else list(PUNJAB_BOARDS)


def chapters_of(level, subject):
    return list(SYLLABUS.get(level, {}).get(subject, []))


def subjects_of(level):
    return list(SYLLABUS.get(level, {}).keys())

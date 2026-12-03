#!/usr/bin/env python3
"""Audit the question banks: can every level + subject fill the
largest standard request (25 MCQs + 25 short + 8 long) with valid,
unique questions?

    python scripts/check_bank.py

Exits non-zero and prints the failing combinations if any subject
falls short. Run it after editing the JSON banks in
``src/punjab_test_studio/data/``.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(
    os.path.abspath(__file__)), "..", "src"))

from punjab_test_studio.core import generate_paper, subjects_of  # noqa: E402
from punjab_test_studio.core.constants import LEVEL_ORDER  # noqa: E402

WANT = {"mcq_count": 25, "short_count": 25, "long_count": 8}


def main():
    failures = []
    total = 0
    for level in LEVEL_ORDER:
        for subject in subjects_of(level):
            total += 1
            paper = generate_paper(level, subject, **WANT)
            counts = (len(paper["mcqs"]), len(paper["shorts"]),
                      len(paper["longs"]))
            if counts != (25, 25, 8):
                failures.append((level, subject, counts))
            for mcq in paper["mcqs"]:
                if mcq["answer"] not in mcq["options"]:
                    failures.append((level, subject, "bad answer"))
    if failures:
        print("FAILED combinations:")
        for item in failures:
            print("  ", item)
        return 1
    print("OK: all %d level/subject combinations fill 25 + 25 + 8 "
          "with valid answers." % total)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

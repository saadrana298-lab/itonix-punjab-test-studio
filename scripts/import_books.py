#!/usr/bin/env python3
"""Copy every book PDF from a local folder into the books/ folder.

Usage::

    python scripts/import_books.py "C:\\path\\to\\downloaded\\books"
    python scripts/import_books.py ~/books --books-dir /elsewhere/books

The source folder's subfolder structure is preserved, so a folder
holding ``pctb/`` and ``cambridge/`` subfolders fills ``books/`` in
one go. Files already present with the same size are skipped.
This is the same action as Admin Panel -> Import.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(
    os.path.abspath(__file__)), "..", "src"))

from punjab_test_studio.core.books import import_books_from_folder  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="folder holding the book PDFs")
    parser.add_argument("--books-dir", default=None,
                        help="books folder to fill (default: the "
                             "project's books/ folder)")
    args = parser.parse_args()
    if args.books_dir:
        os.environ["PTS_BOOKS_DIR"] = args.books_dir
    result = import_books_from_folder(args.source)
    print("Copied %(copied)d book PDFs, skipped %(skipped)d "
          "(already present)." % result)


if __name__ == "__main__":
    main()

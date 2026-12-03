"""Core domain package: catalogue, generators, engine, rendering.

Everything user-facing (web app, CLI, desktop GUI, notebook) is a thin
shell over this package. The single public entry point most callers
need is :func:`generate_paper`.
"""

from .books import (add_book, add_question, add_questions_bulk,
                    books_dir, books_summary, custom_bank_for,
                    delete_book, delete_question,
                    import_books_from_folder, list_books,
                    load_catalog, read_custom_books,
                    read_custom_questions)
from .catalog import (boards_for, chapters_of, is_cambridge,
                      level_label, subjects_of)
from .constants import (CAMBRIDGE_BOARDS, LEVEL_LABELS, LEVEL_ORDER,
                        PRESETS, PUNJAB_BOARDS)
from .engine import generate_paper
from .rendering import file_slug, key_text, paper_text
from .storage import (delete_saved, read_saved, save_test,
                      save_text_file, write_saved)

__all__ = [
    "generate_paper",
    "paper_text",
    "key_text",
    "file_slug",
    "level_label",
    "is_cambridge",
    "boards_for",
    "subjects_of",
    "chapters_of",
    "LEVEL_LABELS",
    "LEVEL_ORDER",
    "PUNJAB_BOARDS",
    "CAMBRIDGE_BOARDS",
    "PRESETS",
    "read_saved",
    "write_saved",
    "save_test",
    "delete_saved",
    "save_text_file",
    "books_dir",
    "load_catalog",
    "list_books",
    "books_summary",
    "read_custom_books",
    "add_book",
    "delete_book",
    "import_books_from_folder",
    "read_custom_questions",
    "custom_bank_for",
    "add_question",
    "add_questions_bulk",
    "delete_question",
]

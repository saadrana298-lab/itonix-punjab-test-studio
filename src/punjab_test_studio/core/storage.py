"""Persistence for generated papers and the saved-tests library.

Two kinds of files are written:

  * paper exports — plain ``.txt`` files, written wherever the caller
    asks (:func:`save_text_file`);
  * the saved-tests library — one JSON file holding every paper the
    user chose to keep. Its location is, in order:
    ``$PTS_SAVED_TESTS_FILE``, ``$PTS_DATA_DIR/punjab_saved_tests.json``,
    or ``./punjab_saved_tests.json`` in the working directory
    (the original single-file behaviour).
"""

import json
import os


def default_save_path():
    """Resolve the saved-tests library path (see module docstring)."""
    direct = os.environ.get("PTS_SAVED_TESTS_FILE")
    if direct:
        return direct
    data_dir = os.environ.get("PTS_DATA_DIR")
    if data_dir:
        return os.path.join(data_dir, "punjab_saved_tests.json")
    return os.path.join(os.getcwd(), "punjab_saved_tests.json")


SAVE_FILE = default_save_path()


def save_text_file(text, filename):
    """Write ``text`` to ``filename`` (UTF-8) and return the filename."""
    with open(filename, "w", encoding="utf-8") as handle:
        handle.write(text)
    return filename


def read_saved(path=None):
    """Return the saved-tests list; ``[]`` when no library exists."""
    path = path or SAVE_FILE
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def write_saved(items, path=None):
    """Overwrite the saved-tests library with ``items``."""
    path = path or SAVE_FILE
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(items, handle, ensure_ascii=False, indent=1)
    return path


def save_test(paper, path=None):
    """Append ``paper`` (a paper dict) to the library; returns it."""
    items = read_saved(path)
    items.append(paper)
    write_saved(items, path)
    return paper


def delete_saved(index, path=None):
    """Delete the saved test at ``index``; returns the removed paper."""
    items = read_saved(path)
    removed = items.pop(index)
    write_saved(items, path)
    return removed


__all__ = [
    "SAVE_FILE",
    "default_save_path",
    "save_text_file",
    "read_saved",
    "write_saved",
    "save_test",
    "delete_saved",
]

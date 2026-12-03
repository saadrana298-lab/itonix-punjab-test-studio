# Books

## The books folder

All books live in one folder — `books/` at the project root (see
`books/README.md` inside it). It holds the PCTB books under
`pctb/class-9` … `pctb/class-12`, the Cambridge books under
`cambridge/igcse`, `cambridge/o-level` and `cambridge/a-level`,
books uploaded by hand under `manual/`, and the runtime files
`custom_books.json` / `custom_questions.json` for everything added
through the Admin Panel.

`books/books_catalog.json` (also shipped inside the package as
`punjab_test_studio/data/books_catalog.json`) lists every
downloaded book: title, level, the exact path its PDF belongs at
inside the books folder, and its size in bytes. The PDFs themselves
are several GB in total, so they are not bundled in the ZIP — fill
the folder once (Admin Panel import, `scripts/import_books.py`, or
by copying files to their catalog paths) and the app works fully
offline; the question banks built from the books ship inside the
package regardless.

## Adding a book manually

Two ways, both on the Admin Panel (`/admin`):

1. **Books → Add a book manually** — title, level, subject, author,
   publisher, edition, year, medium, chapters, and an optional PDF
   upload (stored in `books/manual/`).
2. **Manual questions** — after registering the book, add its
   questions for its level + subject, one by one or by bulk paste.
   They are stored in `books/custom_questions.json` and merged into
   the bank used by `generate_paper`, ahead of the built-in bank
   for that subject.

Programmatically, the same functions are in
`punjab_test_studio.core.books`: `add_book`, `add_question`,
`add_questions_bulk`, `list_books`, `import_books_from_folder`.

## Which subjects are book-based

See the README's "Book-based banks" table. Only new-syllabus
editions are used for banks; old editions are never added — the
catalog marks copies that were rejected for that reason with the
status `rejected-old-edition`, and they exist in the download
collection only as a record, not as a bank source.

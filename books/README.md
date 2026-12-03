# Books folder

This is the one folder that holds **all the books** of Punjab Test
Studio. Everything book-related lives here:

```
books/
  books_catalog.json   every downloaded book + the exact path its
                       PDF belongs at inside this folder
  pctb/class-9/        PCTB textbooks, Class 9
  pctb/class-10/       PCTB textbooks, Class 10
  pctb/class-11/       PCTB textbooks, Class 11
  pctb/class-12/       PCTB textbooks, Class 12
  cambridge/igcse/     Cambridge IGCSE books
  cambridge/o-level/   Cambridge O Level books
  cambridge/a-level/   Cambridge A Level books
  manual/              books uploaded from the Admin Panel
  custom_books.json    created at runtime — books added manually
  custom_questions.json  created at runtime — questions added
                       manually (used in generated papers)
```

## Why the PDFs are not inside the ZIP

The full book collection is several GB of PDFs, so the book *files*
cannot travel inside the small installable ZIP. What ships in the
ZIP is:

- this folder, with its full structure, and
- `books_catalog.json` — the complete list of books (title, level,
  file path inside this folder, size), and
- the question banks that were built from the books (inside the
  package), so tests generate from the books **offline** either way.

## Filling this folder — pick one

1. **Admin Panel → Import** (easiest): open
   `http://127.0.0.1:5000/admin`, paste the path of the folder that
   already holds the downloaded books, and every PDF is copied here
   keeping its `pctb/` / `cambridge/` subfolders.
2. **Command line:**
   `python scripts/import_books.py "C:\path\to\downloaded\books"`
3. **By hand:** copy each PDF to the exact path listed for it in
   `books_catalog.json`.
4. **One book at a time:** Admin Panel → Books → *Add a book
   manually* — attach the PDF and it lands in `manual/`.

Once a PDF sits at its catalog path, the Admin Panel shows that
book as **Present**, and it can be downloaded from the panel.

## Adding a book manually

Admin Panel → Books → *Add a book manually* registers a new book
(details + optional PDF). Then Admin Panel → *Manual questions*
lets you type or paste that book's MCQs / short / long questions.
Manual questions are stored in `custom_questions.json` in this
folder and are merged into paper generation automatically — a
manually added book really feeds the tests.

The folder location can be changed with the `PTS_BOOKS_DIR`
environment variable (or `PTS_DATA_DIR`, which puts it in
`PTS_DATA_DIR/books`).

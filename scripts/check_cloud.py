"""Verify private storage with a temporary PDF, then remove the test record/file.

Run only against the development/preview environment with its real credentials.
"""
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from punjab_test_studio.web import create_app
from punjab_test_studio.web.cloud_books import add_book, download_book, delete_book
from punjab_test_studio.web.pdf_export import paper_pdf
from punjab_test_studio.core import generate_paper
from vercel.blob import sync as blob

app = create_app()
assert app.config['CLOUD_STORAGE'] and app.config['DATABASE_URL']
book = None
try:
    with app.app_context():
        data = paper_pdf(generate_paper('10', 'Physics'))
        book = add_book({'title': 'Storage smoke ' + uuid.uuid4().hex}, data, 'smoke.pdf')
    with app.app_context():
        downloaded, _ = download_book(book['file'])
        assert downloaded == data
        metadata = blob.head_blob(book['file'])
        try:
            with urllib.request.urlopen(metadata.url, timeout=20) as response:
                raise AssertionError('Private file was accessible without authentication')
        except urllib.error.HTTPError as error:
            assert error.code in (401, 403, 404)
    print('Private upload, durable metadata, exact download, and anonymous-access denial passed.')
finally:
    if book:
        with app.app_context():
            delete_book(book['id'])
        print('Temporary cloud file and metadata removed.')

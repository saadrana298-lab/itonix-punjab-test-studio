from punjab_test_studio.web.pdf_export import paper_pdf
from punjab_test_studio.core import generate_paper


def test_pdf_endpoint_requires_owner(client, app):
    from flask.testing import FlaskClient
    url = client.post('/generate', data={'level': '10', 'subject': 'Physics'}).location
    response = client.get(url + '/paper.pdf')
    assert response.status_code == 200
    assert response.mimetype == 'application/pdf'
    assert response.data.startswith(b'%PDF-')
    assert FlaskClient(app).get(url + '/paper.pdf').status_code == 302


def test_pdf_multipage_watermark_and_no_answers():
    import pymupdf
    paper = generate_paper('10', 'Physics', mcq_count=15, short_count=20, long_count=8)
    pdf = pymupdf.open(stream=paper_pdf(paper), filetype='pdf')
    assert len(pdf) >= 2
    assert 'ITONIX Test Studio' in pdf.metadata['title']
    for page in pdf:
        assert page.get_images()  # logo watermark on all pages
        assert 'Itonix Solutions' in page.get_text()
        assert 'ITONIX Test Studio' in page.get_text()
        assert 'Page ' in page.get_text()
        assert 'ANSWER KEY' not in page.get_text()
        resources = pdf.xref_get_key(page.xref, 'Resources')[1]
        assert resources
    assert b'/ca .055' in pdf.tobytes()  # faint fill opacity


def test_pdf_escapes_markup():
    paper = generate_paper(school='<script>test</script>')
    assert paper_pdf(paper).startswith(b'%PDF-')

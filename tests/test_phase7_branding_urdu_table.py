"""Phase 7 tests: custom branding, logo sanitization, expiry gating, Urdu Nastaliq PDFs, and blank marking table."""

from datetime import datetime, timedelta, timezone
import io
import re

from flask.testing import FlaskClient
from PIL import Image
import pymupdf

from punjab_test_studio.web.billing import grant_complimentary_membership, revoke_subscription
from punjab_test_studio.web.database import db
from punjab_test_studio.web.pdf_export import paper_pdf
from test_security import register


def _png_bytes(width=120, height=60, color=(16, 47, 45)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="PNG")
    return buf.getvalue()


def test_blank_marking_table_toggle_and_strictly_empty_numeric_cells(app):
    raw = FlaskClient(app)
    csrf = register(raw, "table@example.test")

    # 1. Disabled by default -> omitted from preview AND PDF.
    off_res = raw.post("/api/v1/papers", json={
        "level": "9", "subject": "Physics",
        "mcq_count": 5, "short_count": 4, "long_count": 2,
        "show_marking_table": False,
    }, headers={"X-CSRF-Token": csrf}).get_json()
    html_off = raw.get(f"/paper/{off_res['public_id']}").text
    assert 'class="marking-table"' not in html_off
    pdf_off_text = "\n".join(
        p.get_text() for p in pymupdf.open(stream=raw.get(f"/paper/{off_res['public_id']}/paper.pdf").data, filetype="pdf")
    )
    assert "Obtained Marks" not in pdf_off_text

    # 2. Enabled -> exact horizontal table in preview AND PDF with ALL numeric cells strictly EMPTY!
    on_res = raw.post("/api/v1/papers", json={
        "level": "9", "subject": "Physics",
        "mcq_count": 5, "short_count": 4, "long_count": 2,
        "mcq_marks": 1, "short_marks": 2, "long_marks": 5,
        "show_marking_table": True,
    }, headers={"X-CSRF-Token": csrf}).get_json()
    assert on_res["paper"]["marks"] == 23  # calculated metadata remains intact

    html_on = raw.get(f"/paper/{on_res['public_id']}").text
    assert 'class="marking-table"' in html_on
    # Extract the marking table HTML and assert all 8 <td> cells are strictly empty!
    m = re.search(r'<table class="marking-table"[\s\S]*?</table>', html_on)
    assert m is not None
    table_html = m.group(0)
    for col in ("MCQs", "Short Questions", "Long Questions", "Total", "Total Marks", "Obtained Marks"):
        assert col in table_html
    td_contents = re.findall(r"<td>(.*?)</td>", table_html, flags=re.DOTALL)
    assert len(td_contents) == 8
    assert all(cell.strip() == "" for cell in td_contents)

    # Verify PDF marking table cells via PyMuPDF find_tables(): ALL 8 numeric cells MUST be empty!
    pdf_doc = pymupdf.open(stream=raw.get(f"/paper/{on_res['public_id']}/paper.pdf").data, filetype="pdf")
    page1_text = pdf_doc[0].get_text()
    assert "Total marks: 23" in page1_text
    assert "Total Marks" in page1_text
    assert "Obtained Marks" in page1_text
    tables = pdf_doc[0].find_tables().tables
    marking_tbl = next((t.extract() for t in tables if any("Obtained Marks" in str(c) for row in t.extract() for c in row)), None)
    assert marking_tbl is not None
    # Row 1 = Total Marks, Row 2 = Obtained Marks -> columns 1..4 must be empty!
    for row_idx in (1, 2):
        for col_idx in (1, 2, 3, 4):
            assert (marking_tbl[row_idx][col_idx] or "").strip() == ""


def test_branding_logo_validation_isolation_snapshot_and_expiry_gating(client, app):
    teacher = FlaskClient(app)
    c_t = register(teacher, "brand-teacher@example.test")
    other = FlaskClient(app)
    register(other, "brand-other@example.test")

    # Free user CANNOT save custom branding (403) and Free papers keep ITONIX branding.
    blocked = teacher.post("/api/v1/branding", json={"display_name": "Free Hack Academy"},
                           headers={"X-CSRF-Token": c_t})
    assert blocked.status_code == 403

    # Grant active Premium Teacher membership.
    with app.app_context():
        u = db().execute("SELECT * FROM users WHERE email='brand-teacher@example.test'").fetchone()
        admin = db().execute("SELECT * FROM users WHERE email='teacher@example.test'").fetchone()
        sub = grant_complimentary_membership(
            scope_type="user", target_id=u["id"], plan_code="premium_teacher",
            actor=admin, reason="Branding test", duration_days=30,
        )

    # Reject SVG upload and remote logo URLs (no XSS / SSRF).
    bad_svg = teacher.post("/api/v1/branding", data={
        "display_name": "Bad SVG School",
        "logo": (io.BytesIO(b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"), "logo.svg"),
    }, headers={"X-CSRF-Token": c_t}, content_type="multipart/form-data")
    assert bad_svg.status_code == 400
    bad_url = teacher.post("/api/v1/branding", json={
        "display_name": "SSRF School", "logo_url": "http://169.254.169.254/latest/meta-data/"
    }, headers={"X-CSRF-Token": c_t})
    assert bad_url.status_code == 400

    # Valid raster PNG logo + branding succeeds.
    ok = teacher.post("/api/v1/branding", data={
        "display_name": "Crescent Grammar School",
        "address": "Model Town, Lahore",
        "contact_details": "042-555-0199",
        "header_note": "TERM ASSESSMENT",
        "footer_text": "Crescent Grammar School | Lahore",
        "watermark_mode": "text",
        "watermark_text": "CRESCENT",
        "watermark_opacity": "0.08",
        "logo": (io.BytesIO(_png_bytes()), "crest.png"),
    }, headers={"X-CSRF-Token": c_t}, content_type="multipart/form-data")
    assert ok.status_code == 200

    # Generate a branded paper while Premium is active -> snapshot locks custom branding!
    branded_paper = teacher.post("/api/v1/papers", json={
        "level": "9", "subject": "Physics", "mcq_count": 2, "short_count": 1, "long_count": 0,
    }, headers={"X-CSRF-Token": c_t}).get_json()
    assert branded_paper["paper"]["branding"]["is_custom"] is True
    assert branded_paper["paper"]["branding"]["display_name"] == "Crescent Grammar School"
    branded_pdf_text = "\n".join(
        p.get_text() for p in pymupdf.open(stream=teacher.get(f"/paper/{branded_paper['public_id']}/paper.pdf").data, filetype="pdf")
    )
    assert "CRESCENT GRAMMAR SCHOOL" in branded_pdf_text
    assert "Crescent Grammar School | Lahore" in branded_pdf_text

    # Branding is isolated from other users.
    assert other.get("/api/v1/branding").get_json()["branding"] is None

    # After Premium expires/revokes:
    # 1. Saved branding profile is preserved in DB.
    # 2. Previously generated paper STILL keeps its custom branding snapshot & remains accessible.
    # 3. Editing branding or applying custom branding to NEW papers is blocked (reverts to ITONIX).
    with app.app_context():
        admin = db().execute("SELECT * FROM users WHERE email='teacher@example.test'").fetchone()
        revoke_subscription(sub["id"], actor=admin, reason="Simulate expiry/end")

    assert teacher.get("/api/v1/branding").get_json()["branding"]["display_name"] == "Crescent Grammar School"
    assert teacher.get(f"/paper/{branded_paper['public_id']}/paper.pdf").status_code == 200
    assert teacher.post("/api/v1/branding", json={"display_name": "Should Fail"},
                        headers={"X-CSRF-Token": c_t}).status_code == 403
    new_after = teacher.post("/api/v1/papers", json={
        "level": "9", "subject": "Physics", "mcq_count": 2, "short_count": 0, "long_count": 0,
    }, headers={"X-CSRF-Token": c_t}).get_json()
    assert new_after["paper"]["branding"]["is_custom"] is False


def test_urdu_and_bilingual_nastaliq_pdf_embeds_font_and_renders_marking_table():
    urdu_paper = {
        "school": "ITONIX Test Studio",
        "title": "ماہانہ ٹیسٹ · Monthly Assessment",
        "board": "Lahore Board",
        "medium": "Urdu Medium",
        "cls": "9",
        "clsLabel": "Class 9",
        "subject": "اردو / Physics",
        "chapters": ["حرکت (Kinematics)"],
        "mcqs": [
            {
                "text": "قوت (Force) کا SI یونٹ کیا ہے؟ فارمولا F = ma",
                "options": ["نیوٹن (N)", "جول (J)", "واٹ (W)", "پاسکل (Pa)"],
                "answer": "نیوٹن (N)",
                "marks": 1,
            }
        ],
        "shorts": ["فاصلہ (Distance) اور ہٹاؤ (Displacement) میں فرق بیان کریں۔ اگر v = 10 m/s ہو تو 5 سیکنڈ میں طے شدہ فاصلہ معلوم کریں۔"],
        "longs": ["نیوٹن کے حرکت کے تینوں قوانین مثالوں کے ساتھ تفصیل سے بیان کریں۔"],
        "mcqMarks": 1, "shortMarks": 2, "longMarks": 5,
        "marks": 8, "time": 60, "passing": 40,
        "show_marking_table": True,
    }
    pdf_bytes = paper_pdf(urdu_paper)
    assert pdf_bytes.startswith(b"%PDF-")
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    assert len(doc) >= 1
    fonts = [f[3] for f in doc[0].get_fonts()]
    # Official Noto Nastaliq Urdu AND Noto Sans MUST both be embedded in the PDF!
    assert any("Noto Nastaliq Urdu" in f for f in fonts), f"Embedded fonts were: {fonts}"
    assert any("Noto Sans" in f for f in fonts), f"Embedded fonts were: {fonts}"
    text = "\n".join(p.get_text() for p in doc)
    assert "ANSWER KEY" not in text
    assert "Obtained Marks" in text
    assert "Total Marks" in text
    # Verify marking table cells are strictly empty in Urdu PDF too!
    tables = doc[0].find_tables().tables
    marking_tbl = next((t.extract() for t in tables if any("Obtained Marks" in str(c) for row in t.extract() for c in row)), None)
    assert marking_tbl is not None
    for row_idx in (1, 2):
        for col_idx in (1, 2, 3, 4):
            assert (marking_tbl[row_idx][col_idx] or "").strip() == ""

"""Branded A4 PDF export with PyMuPDF for English and complex scripts (Urdu Nastaliq/Bilingual).

Key guarantees:
- Official Noto Nastaliq Urdu + Noto Sans embedded fonts (SIL OFL 1.1 preserved in data/fonts/).
- True OpenType Nastaliq shaping, RTL flow, generous line height, and isolated LTR spans for
  mixed Urdu/English/math/numbers.
- Optional horizontal blank marking table whose numeric cells in BOTH Total Marks and Obtained Marks
  rows remain strictly EMPTY for teacher handwriting after printing.
- Custom Premium/Institute branding (sanitized raster logo, address, contact, header/footer,
  optional watermark) snapshotted per paper; Free papers retain ITONIX branding.
- Student PDFs NEVER include answer keys.
"""

from html import escape as html_escape
from io import BytesIO
from pathlib import Path
import re
import pymupdf
ROOT = Path(__file__).resolve().parents[1]
FONTS_DIR = ROOT / 'data/fonts'
LOGO = ROOT / 'web/static/img/test-studio-logo.png'
_URDU_RE = re.compile(r'[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]')
# Isolates Latin/math/numeric runs (including surrounding parentheses like (Force) or (N)) inside RTL Urdu.
_LTR_RUN_RE = re.compile(r'(\(?[A-Za-z0-9√][A-Za-z0-9\s.,:;+\-*/=^%()°²³√÷×<>_/\[\]]*[A-Za-z0-9°²³%)]|\(?[A-Za-z0-9]\)?)')
_SQRT_RE = re.compile(r'(?<![A-Za-z0-9_])sqrt\s*\(', re.IGNORECASE)
_SPACED_DATE_RE = re.compile(r'\b\d{1,4}\s+/\s+\d{1,2}\s+/\s+\d{1,4}\b')
_SPACED_DIV_RE = re.compile(
    r'(?<=[0-9)²³]|\b[A-Za-z])\s+/\s+(?=-?(?:[0-9(√]|sqrt\b|[A-Za-z]\b))',
    re.IGNORECASE,
)
_SIMPLE_POW_RE = re.compile(r'(?<=[A-Za-z0-9)])\^(-?\d{1,3})(?![\d^A-Za-z]|\.\d)')
_MATH_GLYPHS = re.compile(r'[\u2190-\u22ff]+')
_UNICODE_SUPERS = {'2': '²', '3': '³'}


def format_math_display(text: str) -> str:
    """Normalize plain-text sqrt(...), spaced numeric/symbolic division, and ²/³ powers for PDF display."""
    out = _SQRT_RE.sub('√(', str(text or ''))
    if re.search(r'\^\d+\^', out):
        return out
    out = _SIMPLE_POW_RE.sub(
        lambda m: _UNICODE_SUPERS[m.group(1)] if m.group(1) in _UNICODE_SUPERS else m.group(0),
        out,
    )
    date_spans = [m.span() for m in _SPACED_DATE_RE.finditer(out)]
    return _SPACED_DIV_RE.sub(
        lambda m: m.group(0) if any(s <= m.start() and m.end() <= e for s, e in date_spans) else ' ÷ ',
        out,
    )


def format_question_html(text: str) -> str:
    """Format question/option text for PyMuPDF HTML with math display, escaping, and bidi isolation."""
    escaped = format_bidi_html(format_math_display(text))
    if contains_urdu(text):
        # Numeric formulas lack a strong LTR character in an RTL paragraph.
        tag = '<span class="ltr">'
        escaped = escaped.replace(tag, tag + '&#8206;').replace('</span>', '&#8206;</span>')
    return _SIMPLE_POW_RE.sub(r'<sup>\1</sup>', escaped)


def contains_urdu(text: str) -> bool:
    return bool(_URDU_RE.search(str(text or '')))


def is_rtl_or_urdu_paper(paper: dict) -> bool:
    medium = str(paper.get('medium') or '').lower()
    if 'urdu' in medium or 'bilingual' in medium:
        return True
    for field in ('school', 'title', 'subject', 'instructions'):
        if contains_urdu(paper.get(field, '')):
            return True
    b = paper.get('branding') or {}
    if isinstance(b, dict):
        for field in ('display_name', 'address', 'contact_details', 'header_note', 'footer_text', 'watermark_text'):
            if contains_urdu(b.get(field, '')):
                return True
    for q in paper.get('mcqs') or []:
        if contains_urdu(q.get('text', '')) or any(contains_urdu(o) for o in (q.get('options') or [])):
            return True
    for q in (paper.get('shorts') or []) + (paper.get('longs') or []):
        if contains_urdu(q):
            return True
    return False


def format_bidi_html(text: str) -> str:
    """Escape text for HTML and wrap embedded Latin/math runs in isolated LTR spans when Urdu is present."""
    raw = str(text or '')
    if not contains_urdu(raw):
        return html_escape(raw).replace('\n', '<br/>')

    parts = []
    pos = 0
    for match in _LTR_RUN_RE.finditer(raw):
        start, end = match.span()
        if start > pos:
            parts.append(html_escape(raw[pos:start]))
        parts.append(f'<span class="ltr">{html_escape(match.group(0))}</span>')
        pos = end
    if pos < len(raw):
        parts.append(html_escape(raw[pos:]))
    return ''.join(parts).replace('\n', '<br/>')


def _section_stats(items, structured_items, default_marks, explicit_total):
    if explicit_total is not None:
        total = int(explicit_total)
    elif structured_items and isinstance(structured_items[0], dict) and 'marks' in structured_items[0]:
        total = sum(int(it.get('marks', default_marks)) for it in structured_items)
    else:
        total = len(items) * default_marks
    uniform = True
    if structured_items and isinstance(structured_items[0], dict) and 'marks' in structured_items[0]:
        uniform = all(int(it.get('marks', default_marks)) == default_marks for it in structured_items)
    return total, uniform


def _load_custom_logo_bytes(branding: dict) -> bytes | None:
    key = (branding or {}).get('logo_storage_key') or ''
    if not key:
        return None
    try:
        from .branding import read_logo_bytes
        return read_logo_bytes(key)
    except Exception:
        return None


def _resolve_branding(paper: dict) -> dict:
    b = paper.get('branding') or {}
    if not isinstance(b, dict) or not b.get('is_custom'):
        return {
            'is_custom': False,
            'display_name': paper.get('school') or 'ITONIX Test Studio',
            'address': '',
            'contact_details': '',
            'header_note': 'ASSESSMENT SERIES',
            'footer_text': 'ITONIX Test Studio | by Itonix Solutions | Practice assessment',
            'logo_bytes': None,
            'watermark_enabled': True,
            'watermark_mode': 'logo',
            'watermark_text': '',
            'watermark_opacity': 0.055,
        }
    try:
        wm_opacity = float(b.get('watermark_opacity', 0.06))
    except (TypeError, ValueError):
        wm_opacity = 0.06
    logo_bytes = _load_custom_logo_bytes(b)
    watermark_mode = b.get('watermark_mode') or 'logo'
    if watermark_mode == 'logo' and not logo_bytes:
        watermark_mode = 'text'
    if watermark_mode == 'text' and not (b.get('watermark_text') or b.get('display_name')):
        watermark_mode = 'none'
    return {
        'is_custom': True,
        'display_name': b.get('display_name') or paper.get('school') or 'ITONIX Test Studio',
        'address': b.get('address') or '',
        'contact_details': b.get('contact_details') or '',
        'header_note': b.get('header_note') or 'ASSESSMENT PAPER',
        'footer_text': b.get('footer_text') or (b.get('display_name') or paper.get('school') or 'ITONIX Test Studio'),
        'logo_bytes': logo_bytes,
        'watermark_enabled': bool(b.get('watermark_enabled', True)),
        'watermark_mode': watermark_mode,
        'watermark_text': b.get('watermark_text') or b.get('display_name') or '',
        'watermark_opacity': max(0.02, min(0.15, wm_opacity)),
    }


def _render_paper(paper: dict, branding: dict) -> bytes:
    english = not is_rtl_or_urdu_paper(paper)
    is_full_urdu = 'urdu' in str(paper.get('medium') or '').lower() and 'bilingual' not in str(paper.get('medium') or '').lower()
    direction = 'rtl' if (is_full_urdu or contains_urdu(paper.get('subject', ''))) else 'ltr'
    rules = paper.get('section_rules') or {}

    css = f"""
    @font-face {{ font-family: "NotoNastaliqUrdu"; src: url("NotoNastaliqUrdu-Regular.ttf"); font-weight: 400; }}
    @font-face {{ font-family: "NotoNastaliqUrdu"; src: url("NotoNastaliqUrdu-Bold.ttf"); font-weight: 700; }}
    @font-face {{ font-family: "NotoSans"; src: url("NotoSans-Regular.ttf"); font-weight: 400; }}
    @font-face {{ font-family: "NotoSans"; src: url("NotoSans-Bold.ttf"); font-weight: 700; }}
    body {{
        font-family: "NotoNastaliqUrdu", "NotoSans", sans-serif;
        direction: {direction};
        font-size: 10.5pt;
        line-height: 2.35;
        color: #111111;
    }}
    .ltr {{ direction: ltr; unicode-bidi: isolate; font-family: "NotoSans", sans-serif; font-size: 9.5pt; }}
    .hdr {{ border-bottom: 1.5pt solid #102f2d; padding-bottom: 6pt; margin-bottom: 10pt; text-align: center; }}
    .school {{ font-weight: 700; font-size: 13pt; color: #102f2d; margin: 0; }}
    .subline {{ font-family: "NotoSans", "NotoNastaliqUrdu", sans-serif; font-size: 8.5pt; color: #445550; line-height: 1.5; margin: 2pt 0; }}
    .subline-ltr {{ direction: ltr; unicode-bidi: isolate; font-family: "NotoSans", sans-serif; font-size: 8.5pt; color: #445550; line-height: 1.5; margin: 2pt 0; text-align: center; }}
    .inst-ltr {{ direction: ltr; unicode-bidi: isolate; font-family: "NotoSans", sans-serif; font-size: 8.5pt; color: #445550; line-height: 1.5; margin: 2pt 0; text-align: left; }}
    .subject {{ font-weight: 700; font-size: 15pt; margin: 4pt 0; }}
    .meta-table {{ width: 100%; border-collapse: collapse; border-top: 0.8pt solid #222; border-bottom: 0.8pt solid #222; margin: 8pt 0; direction: ltr; font-family: "NotoSans", "NotoNastaliqUrdu", sans-serif; font-size: 9pt; line-height: 1.6; }}
    .meta-table td {{ padding: 4pt 6pt; }}
    .mark-table {{ width: 100%; border-collapse: collapse; table-layout: fixed; margin: 8pt 0 10pt 0; direction: ltr; font-family: "NotoSans", sans-serif; font-size: 8.5pt; line-height: 1.4; }}
    .mark-table th, .mark-table td {{ border: 0.8pt solid #102f2d; padding: 5pt 6pt; text-align: center; height: 26pt; }}
    /* Story can repeat earlier background fills behind later pages. Use ruled headers. */
    .mark-table th {{ font-weight: 700; height: 20pt; }}
    .mark-table td.row-lbl {{ font-weight: 700; text-align: left; }}
    .student-row {{ direction: ltr; text-align: left; font-family: "NotoSans", sans-serif; font-size: 8.5pt; line-height: 1.8; margin: 6pt 0; }}
    .sec-head {{ border-top: 0.8pt solid #102f2d; border-bottom: 0.6pt solid #88a09a; padding: 5pt 8pt; font-weight: 700; margin: 12pt 0 6pt 0; line-height: 1.9; }}
    .q-block {{ break-inside: avoid; page-break-inside: avoid; margin-bottom: 4pt; }}
    .q-item {{ margin: 4pt 0 6pt 0; page-break-inside: avoid; break-inside: avoid; }}
    .sec-head {{ page-break-after: avoid; break-after: avoid; }}
    .opt-table {{ width: 100%; border-collapse: collapse; margin: 2pt 0 6pt 0; }}
    .opt-table td {{ width: 50%; padding: 2pt 8pt; vertical-align: top; }}
    .opt-table .q-item {{ margin: 0; }}
    .q-item.ltr {{ text-align: left; line-height: 1.5; }}
    """

    if english:
        css += """
        @font-face {font-family: NotoMath; src: url("NotoSansMath-Regular.ttf");}
        .math {font-family: NotoMath;}
        body {font-family: NotoSans; line-height: 1.45;}
        .q-item, .q-item.ltr { margin: 2pt 0 4pt; line-height: 1.45; }
        .opt-table td {padding: 1pt 6pt;}
        .opt-table .ltr {font-size: 8.5pt;}
        .sec-head {line-height: 1.4; margin: 8pt 0 4pt;}
        .school {text-transform: uppercase;}
        """
    # Keep short Urdu quizzes compact without reducing Nastaliq line spacing.
    if is_full_urdu and sum(len(paper.get(k) or []) for k in ("mcqs", "shorts", "longs")) <= 5:
        css += """
        .hdr { margin-bottom: 4pt; padding-bottom: 3pt; }
        .meta-table, .mark-table { margin: 4pt 0; }
        .mark-table th, .mark-table td { padding: 3pt 5pt; }
        .sec-head { margin: 6pt 0 3pt; padding: 3pt 8pt; }
        .opt-table td { padding: 1pt 8pt; }
        """

    ver_tag = f' · <span class="ltr">VERSION {html_escape(paper["version_label"])}</span>' if paper.get('version_label') else ''
    contact_parts = [x for x in (branding['address'], branding['contact_details']) if x]
    contact_joined = " · ".join(contact_parts)
    contact_cls = 'subline' if contains_urdu(contact_joined) else 'subline-ltr'
    contact_html = f'<div class="{contact_cls}">{format_bidi_html(contact_joined)}</div>' if contact_parts else ''

    # Exact horizontal blank marking table (ALL numeric cells strictly empty!).
    marking_html = ''
    if paper.get('show_marking_table'):
        marking_html = (
            '<table class="mark-table">'
            '<tr><th style="width:24%;">&nbsp;</th><th style="width:19%;">MCQs</th><th style="width:21%;">Short Questions</th><th style="width:21%;">Long Questions</th><th style="width:15%;">Total</th></tr>'
            '<tr><td class="row-lbl" style="width:24%;">Total Marks</td><td style="width:19%;"></td><td style="width:21%;"></td><td style="width:21%;"></td><td style="width:15%;"></td></tr>'
            '<tr><td class="row-lbl" style="width:24%;">Obtained Marks</td><td style="width:19%;"></td><td style="width:21%;"></td><td style="width:21%;"></td><td style="width:15%;"></td></tr>'
            '</table>'
        )

    instructions = paper.get('instructions') or (
        'تمام سوالات حل کریں۔ کثیرالانتخابی سوالات میں درست جواب منتخب کریں۔'
        if is_full_urdu else
        'Attempt all questions. Choose one correct option per MCQ. Marks are indicated for each section.'
    )

    if not paper.get("instructions") and any(not rule.get("compulsory", True) for rule in rules.values()):
        instructions = ("ہر حصے کی ہدایات کے مطابق سوالات حل کریں۔" if is_full_urdu
                        else "Follow the choice instructions for each section.")

    def numbered(label, text):
        if english:
            content = format_question_html(str(text))
            content = _MATH_GLYPHS.sub(r'<span class="math">\g<0></span>', content)
            return f'<div class="q-item ltr">{label} {content}</div>'
        if contains_urdu(text):
            return f'<div class="q-item" dir="rtl"><span class="ltr">{label}</span> {format_question_html(text)}</div>'
        return f'<div class="q-item ltr" dir="ltr">{label} {format_question_html(text)}</div>'

    sections_html = []
    if paper.get('mcqs'):
        mcq_tot, uniform = _section_stats(paper['mcqs'], paper['mcqs'], paper['mcqMarks'], paper.get('mcqTotalMarks'))
        m_rule = rules.get('mcq')
        m_attempt = ''
        if m_rule and not m_rule.get('compulsory', True):
            m_attempt = f' · <span class="ltr">Attempt any {int(m_rule["attempt_count"])} out of {len(paper["mcqs"])}</span>'
        sec_title = f'حصہ معروضی · <span class="ltr">SECTION A — {mcq_tot} marks</span>{m_attempt}'
        if english:
            sec_title = f"SECTION A - OBJECTIVE — {mcq_tot} marks{m_attempt}"
        blocks = [f'<div class="sec-head">{sec_title}</div>']
        for idx, q in enumerate(paper['mcqs'], 1):
            opts = q['options']
            suffix = '' if uniform else f" [{int(q.get('marks', paper['mcqMarks']))} marks]"
            blocks.append(
                '<div class="q-block">'
                + numbered(f'{idx}.', q["text"] + suffix) +
                '<table class="opt-table">'
                f'<tr><td>{numbered("(A)", opts[0])}</td>'
                f'<td>{numbered("(B)", opts[1])}</td></tr>'
                f'<tr><td>{numbered("(C)", opts[2])}</td>'
                f'<td>{numbered("(D)", opts[3])}</td></tr>'
                '</table>'
                '</div>'
            )
        sections_html.append('<div class="q-block">' + ''.join(blocks[:2]) + '</div>' + ''.join(blocks[2:]))

    for kind_key, ur_label, en_label, items, structured, marks, explicit_total in [
        ('short', 'حصہ انشائیہ (مختصر سوالات)', 'SECTION B - SHORT QUESTIONS', paper.get('shorts') or [], paper.get('short_items') or [], paper['shortMarks'], paper.get('shortTotalMarks')),
        ('long', 'حصہ انشائیہ (تفصیلی سوالات)', 'SECTION C - LONG QUESTIONS', paper.get('longs') or [], paper.get('long_items') or [], paper['longMarks'], paper.get('longTotalMarks')),
    ]:
        if not items:
            continue
        sec_rule = rules.get(kind_key)
        tot, uniform = _section_stats(items, structured, marks, explicit_total)
        attempt_note = ''
        if sec_rule and not sec_rule.get('compulsory', True):
            attempt_note = f' · <span class="ltr">Attempt any {int(sec_rule["attempt_count"])} out of {len(items)}</span>'
        prefix = '' if english else ur_label + ' · '
        blocks = [f'<div class="sec-head">{prefix}<span class="ltr">{en_label} — {tot} marks</span>{attempt_note}</div>']
        for idx, q_text in enumerate(items, 1):
            item = structured[idx - 1] if idx <= len(structured) else {}
            suffix = '' if uniform else f" [{int(item.get('marks', marks))} marks]"
            blocks.append(numbered(f'{idx}.', q_text + suffix))
        sections_html.append('<div class="q-block">' + ''.join(blocks[:2]) + '</div>' + ''.join(blocks[2:]))

    inst_cls = 'subline' if contains_urdu(instructions) else 'inst-ltr'
    display = branding['display_name']
    if english:
        display = display.upper()
    note = format_bidi_html(branding.get('header_note', ''))
    year = html_escape(str(paper.get('exam_year') or ''))
    body_html = (
        '<div class="hdr">'
        f'<div class="subline">{note} {year}</div>'
        f'<div class="school" dir="{"rtl" if contains_urdu(branding["display_name"]) else "ltr"}">{format_bidi_html(display)}</div>'
        f'{contact_html}'
        f'<div class="subject">{format_bidi_html(paper["subject"])}{ver_tag}</div>'
        f'<div class="subline-ltr">{format_bidi_html(paper["title"])} · <span class="ltr">{html_escape(paper["clsLabel"])} · {html_escape(paper["board"])} · {html_escape(paper["medium"])}</span></div>'
        '</div>'
        '<table class="meta-table" dir="ltr"><tr>'
        f'<td><span class="ltr">Time: {int(paper["time"])} minutes</span></td>'
        f'<td style="text-align:right;"><span class="ltr">Total marks: {int(paper["marks"])}</span></td>'
        '</tr></table>'
        f'{marking_html}'
        '<div class="student-row" dir="ltr">Name: _____________________ &nbsp;&nbsp; Roll No.: _____________ &nbsp;&nbsp; Date: __________</div>'
        f'<div class="{inst_cls}"><strong>Instructions:</strong> {format_bidi_html(instructions)}</div>'
        + ''.join(sections_html)
    )

    archive = pymupdf.Archive(str(FONTS_DIR))
    story = pymupdf.Story(html=body_html, user_css=css, archive=archive)
    raw_buf = BytesIO()
    writer = pymupdf.DocumentWriter(raw_buf)
    mediabox = pymupdf.paper_rect('a4')
    content_rect = pymupdf.Rect(42, 50, mediabox.width - 42, mediabox.height - 54)
    page_count = 0
    more = 1
    while more:
        page_count += 1
        if page_count > 200:
            raise ValueError("Paper exceeds page limit.")
        dev = writer.begin_page(mediabox)
        more, _ = story.place(content_rect)
        story.draw(dev)
        writer.end_page()
    writer.close()

    # Post-process with PyMuPDF to stamp header logo, faint watermark, and consistent page footers.
    pdf_doc = pymupdf.open(stream=raw_buf.getvalue(), filetype='pdf')
    pdf_doc.set_metadata({
        'title': f"{paper['clsLabel']} {paper['subject']} - {branding['display_name']}",
        'author': branding['display_name'] if branding['is_custom'] else 'Itonix Solutions',
    })
    overlay_css = """
    @font-face { font-family: "NotoNastaliqUrdu"; src: url("NotoNastaliqUrdu-Regular.ttf"); font-weight: 400; }
    @font-face { font-family: "NotoSans"; src: url("NotoSans-Regular.ttf"); font-weight: 400; }
    .wm-txt { font-family: "NotoNastaliqUrdu", "NotoSans", sans-serif; font-size: 28pt; color: #102f2d; text-align: center; line-height: 2.0; }
    .ftr-txt { font-family: "NotoNastaliqUrdu", "NotoSans", sans-serif; font-size: 7.5pt; color: #102f2d; line-height: 1.6; }
    .ltr { direction: ltr; unicode-bidi: isolate; font-family: "NotoSans", sans-serif; }
    """
    wm_bytes = branding['logo_bytes'] if branding['logo_bytes'] else LOGO.read_bytes()
    for idx, page in enumerate(pdf_doc, 1):
        # Watermark overlay (subtle, print-safe).
        if branding['watermark_enabled'] and branding['watermark_mode'] != 'none':
            if branding['watermark_mode'] == 'text' and branding['watermark_text']:
                wm_str = branding['watermark_text'][:80]
                if contains_urdu(wm_str):
                    wm_rect = pymupdf.Rect(60, mediabox.height / 2 - 48, mediabox.width - 60, mediabox.height / 2 + 48)
                    page.insert_htmlbox(
                        wm_rect,
                        f'<div class="wm-txt" dir="rtl">{format_bidi_html(wm_str)}</div>',
                        css=overlay_css,
                        archive=archive,
                        opacity=branding['watermark_opacity'],
                        overlay=False,
                    )
                else:
                    size = min(34, (mediabox.width - 100) / max(1, pymupdf.get_text_length(wm_str, fontsize=1)))
                    width = pymupdf.get_text_length(wm_str, fontsize=size)
                    page.insert_text(
                        pymupdf.Point((mediabox.width - width) / 2, mediabox.height / 2),
                        wm_str, fontsize=size, color=(0.06, 0.18, 0.17),
                        fill_opacity=branding['watermark_opacity'], overlay=False,
                    )
            else:
                # Place faint raster watermark behind text (overlay=False).
                wm_w = 240
                wm_h = 120
                rect = pymupdf.Rect(
                    (mediabox.width - wm_w) / 2, (mediabox.height - wm_h) / 2,
                    (mediabox.width + wm_w) / 2, (mediabox.height + wm_h) / 2,
                )
                page.insert_image(rect, stream=wm_bytes, keep_proportion=True, overlay=False)
                # A background image has its own content stream. Limit alpha to that stream.
                stream = page.get_contents()[0]
                opacity = branding['watermark_opacity']
                resources = int(pdf_doc.xref_get_key(page.xref, "Resources")[1].split()[0])
                pdf_doc.xref_set_key(resources, "ExtGState/LogoOpacity", f"<< /ca {opacity:.4f} >>")
                pdf_doc.update_stream(stream, b"q /LogoOpacity gs\n" +
                                      pdf_doc.xref_stream(stream) + b"\nQ")

        # Header logo on page 1.
        if idx == 1 and (branding['logo_bytes'] or not branding['is_custom']):
            logo_rect = pymupdf.Rect(42, 16, 132, 46)
            page.insert_image(logo_rect, stream=wm_bytes, keep_proportion=True)

        # Footer rule + text + page number.
        page.draw_line(
            pymupdf.Point(42, mediabox.height - 38),
            pymupdf.Point(mediabox.width - 42, mediabox.height - 38),
            color=(0.06, 0.18, 0.17), width=0.7,
        )
        ftr_str = branding['footer_text'][:100]
        if contains_urdu(ftr_str):
            ftr_rect = pymupdf.Rect(42, mediabox.height - 36, mediabox.width - 90, mediabox.height - 8)
            page.insert_htmlbox(
                ftr_rect,
                f'<div class="ftr-txt" dir="rtl">{format_bidi_html(ftr_str)}</div>',
                css=overlay_css,
                archive=archive,
            )
        else:
            page.insert_text(
                pymupdf.Point(42, mediabox.height - 26),
                ftr_str, fontsize=7.5, color=(0.06, 0.18, 0.17),
            )
        page.insert_text(
            pymupdf.Point(mediabox.width - 80, mediabox.height - 26),
            f'Page {idx}', fontsize=7.5, color=(0.06, 0.18, 0.17),
        )

    pdf_doc.subset_fonts()
    out_bytes = pdf_doc.tobytes(garbage=3, deflate=True)
    pdf_doc.close()
    return out_bytes


def paper_pdf(paper: dict) -> bytes:
    """Export an A4 student paper PDF (never contains answer keys)."""
    branding = _resolve_branding(paper)
    return _render_paper(paper, branding)

"""Branded A4 PDF export with ReportLab (English) and PyMuPDF HarfBuzz/FriBidi (Urdu Nastaliq/Bilingual).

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
from xml.sax.saxutils import escape as xml_escape

import pymupdf
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image, KeepTogether, Paragraph,
    SimpleDocTemplate, Spacer, Table, TableStyle,
)

ROOT = Path(__file__).resolve().parents[1]
FONTS_DIR = ROOT / 'data/fonts'
LOGO = ROOT / 'web/static/img/test-studio-logo.png'
_logo_width, _logo_height = ImageReader(str(LOGO)).getSize()
LOGO_RATIO = _logo_height / _logo_width

for name, file in [('Noto', 'NotoSans-Regular.ttf'), ('NotoBold', 'NotoSans-Bold.ttf')]:
    pdfmetrics.registerFont(TTFont(name, str(FONTS_DIR / file)))
pdfmetrics.registerFontFamily('Noto', normal='Noto', bold='NotoBold', italic='Noto', boldItalic='NotoBold')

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
pdfmetrics.registerFont(TTFont('NotoMath', str(FONTS_DIR / 'NotoSansMath-Regular.ttf')))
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


def _reportlab_blank_marking_table(normal_style, bold_style):
    """Exact horizontal marking table with ALL numeric cells strictly EMPTY for handwriting."""
    def p(txt, style=normal_style):
        return Paragraph(xml_escape(txt), style)

    rows = [
        ['', p('MCQs', bold_style), p('Short Questions', bold_style), p('Long Questions', bold_style), p('Total', bold_style)],
        [p('Total Marks', bold_style), '', '', '', ''],
        [p('Obtained Marks', bold_style), '', '', '', ''],
    ]
    tbl = Table(rows, colWidths=[38 * mm, 34 * mm, 36 * mm, 36 * mm, 32 * mm], rowHeights=[8 * mm, 10.5 * mm, 10.5 * mm])
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.75, colors.HexColor('#102f2d')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#eef2f0')),
        ('BACKGROUND', (0, 1), (0, 2), colors.HexColor('#f7faf8')),
        ('ALIGN', (1, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    return tbl


def _render_english_reportlab_pdf(paper: dict, branding: dict) -> bytes:
    stream = BytesIO()
    doc = SimpleDocTemplate(
        stream, pagesize=A4, rightMargin=17 * mm, leftMargin=17 * mm,
        topMargin=14 * mm, bottomMargin=20 * mm,
        title=f"{paper['clsLabel']} {paper['subject']} - {branding['display_name']}",
        author=branding['display_name'] if branding['is_custom'] else 'Itonix Solutions',
    )
    normal = ParagraphStyle('body', fontName='Noto', fontSize=10, leading=15, spaceAfter=6)
    small = ParagraphStyle('small', parent=normal, fontSize=8, leading=12)
    small_bold = ParagraphStyle('small_bold', parent=small, fontName='NotoBold')
    centered = ParagraphStyle('center', parent=normal, alignment=TA_CENTER)
    heading = ParagraphStyle('heading', parent=centered, fontName='NotoBold', fontSize=17, leading=23)
    section = ParagraphStyle(
        'section', parent=normal, fontName='NotoBold', fontSize=10,
        leading=16, spaceBefore=12, spaceAfter=8, keepWithNext=True,
        backColor=colors.HexColor('#eef2f0'), borderPadding=7,
    )

    def para(text, style=normal):
        return Paragraph(xml_escape(str(text)).replace('\n', '<br/>'), style)

    def question_text(text, style=normal):
        # Format plain-text math before XML escaping; simple powers render as Unicode ²/³ or ReportLab <super>.
        safe = xml_escape(format_math_display(text)).replace('\n', '<br/>')
        safe = _SIMPLE_POW_RE.sub(r'<super>\1</super>', safe)
        safe = _MATH_GLYPHS.sub(r'<font name="NotoMath">\g<0></font>', safe)
        return Paragraph(safe, style)

    custom_logo_bytes = branding['logo_bytes']
    if custom_logo_bytes:
        logo_reader = ImageReader(BytesIO(custom_logo_bytes))
        lw, lh = logo_reader.getSize()
        ratio = lh / float(lw)
        hdr_w = min(45 * mm, 20 * mm / max(ratio, 0.2))
        hdr_logo = Image(BytesIO(custom_logo_bytes), width=hdr_w, height=hdr_w * ratio)
    else:
        logo_reader = str(LOGO)
        ratio = LOGO_RATIO
        hdr_logo = '' if branding['is_custom'] else Image(str(LOGO), width=65 * mm, height=65 * mm * LOGO_RATIO)

    def on_page(canvas, document):
        if branding['watermark_enabled'] and branding['watermark_mode'] != 'none':
            canvas.saveState()
            canvas.setFillAlpha(branding['watermark_opacity'])
            if branding['watermark_mode'] == 'text' and branding['watermark_text']:
                mark = branding['watermark_text'][:80]
                width = canvas.stringWidth(mark, 'NotoBold', 38)
                canvas.setFont('NotoBold', 38 * min(1, A4[0] * 0.9 / max(1, width)))
                canvas.setFillColor(colors.HexColor('#102f2d'), alpha=branding['watermark_opacity'])
                canvas.translate(A4[0] / 2, A4[1] / 2)
                canvas.rotate(35)
                canvas.drawCentredString(0, 0, mark)
            else:
                wm_w = 130 * mm if custom_logo_bytes else 150 * mm
                wm_h = wm_w * ratio
                if wm_h > 140 * mm:
                    wm_h = 140 * mm
                    wm_w = wm_h / max(ratio, 0.1)
                src = ImageReader(BytesIO(custom_logo_bytes)) if custom_logo_bytes else str(LOGO)
                canvas.drawImage(
                    src, (A4[0] - wm_w) / 2, (A4[1] - wm_h) / 2,
                    width=wm_w, height=wm_h, preserveAspectRatio=True, mask='auto',
                )
            canvas.restoreState()

        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor('#102f2d'))
        canvas.line(17 * mm, 15 * mm, A4[0] - 17 * mm, 15 * mm)
        canvas.setFont('Noto', 7)
        if document.page > 1:
            ver_tag = f" | Version {paper['version_label']}" if paper.get('version_label') else ""
            canvas.drawString(17 * mm, A4[1] - 9 * mm, f"{paper['clsLabel']} | {paper['subject']} | {paper['board']}{ver_tag}")
        canvas.setFillColor(colors.HexColor('#102f2d'))
        canvas.drawString(17 * mm, 11 * mm, branding['footer_text'][:110])
        canvas.drawRightString(A4[0] - 17 * mm, 11 * mm, f'Page {document.page}')
        canvas.restoreState()

    right_hdr_lines = [branding['header_note'], paper['board']]
    if paper.get('version_label'):
        right_hdr_lines.append(f"VERSION {paper['version_label']}")
    header = Table([[hdr_logo, para('\n'.join(right_hdr_lines), small)]], colWidths=[112 * mm, 64 * mm])
    header.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LINEBELOW', (0, 0), (-1, -1), 1, colors.HexColor('#102f2d')),
    ]))

    ver_line = f" | VERSION {paper['version_label']}" if paper.get('version_label') else ""
    year_line = f" | {paper['exam_year']}" if paper.get('exam_year') else ""
    story = [header, Spacer(1, 5 * mm), para(branding['display_name'].upper(), centered)]
    if branding['address'] or branding['contact_details']:
        contact_line = ' · '.join(x for x in (branding['address'], branding['contact_details']) if x)
        story.append(para(contact_line, ParagraphStyle('addr', parent=centered, fontSize=8, leading=11)))
    story += [
        para(paper['subject'].upper() + ver_line, heading),
        para(paper['title'] + ' | ' + paper['clsLabel'] + year_line, centered),
        para('Practice assessment | ' + paper['medium'], centered),
        Spacer(1, 3 * mm),
    ]
    meta = Table([[para(f"Time: {paper['time']} minutes"), para(f"Total marks: {paper['marks']}")]], colWidths=[110 * mm, 66 * mm])
    meta.setStyle(TableStyle([('LINEABOVE', (0, 0), (-1, -1), .6, colors.black), ('LINEBELOW', (0, 0), (-1, -1), .6, colors.black)]))
    story += [meta, Spacer(1, 4 * mm)]

    # Optional blank marking table (ALL numeric cells strictly empty for handwriting).
    if paper.get('show_marking_table'):
        story += [_reportlab_blank_marking_table(small, small_bold), Spacer(1, 4 * mm)]

    instructions = paper.get('instructions') or (
        'Attempt all questions. Choose one correct option per MCQ. '
        'Write answers on a separate answer sheet. Marks are indicated for each section.'
    )
    story += [
        para('Name: _______________________    Roll no.: ______________    Date: __________', small),
        para('Instructions: ' + instructions, small),
    ]

    rules = paper.get('section_rules') or {}
    for kind_key, label, items, structured, marks, explicit_total, instruction in [
        ('mcq', 'SECTION A - OBJECTIVE', paper['mcqs'], paper['mcqs'], paper['mcqMarks'], paper.get('mcqTotalMarks'), 'Choose the correct answer.'),
        ('short', 'SECTION B - SHORT ANSWERS', paper['shorts'], paper.get('short_items') or [], paper['shortMarks'], paper.get('shortTotalMarks'), 'Give brief answers to all questions.'),
        ('long', 'SECTION C - LONG QUESTIONS', paper['longs'], paper.get('long_items') or [], paper['longMarks'], paper.get('longTotalMarks'), 'Answer all questions in detail. Show working or diagrams where appropriate.'),
    ]:
        if not items:
            continue
        sec_rule = rules.get(kind_key)
        total_sec, uniform = _section_stats(items, structured, marks, explicit_total)
        if sec_rule and not sec_rule.get('compulsory', True):
            marks_label = f"(Attempt any {sec_rule['attempt_count']} of {len(items)}: {sec_rule['attempt_count']} x {sec_rule['marks_each']} = {total_sec} marks)"
            instruction = f"Attempt any {sec_rule['attempt_count']} out of {len(items)} questions."
        else:
            marks_label = f"({len(items)} x {marks} = {total_sec} marks)" if uniform else f"({total_sec} marks)"
        # Fit the opening block to the space remaining on this page. A heading
        # and its instructions travel with the first question if they don't fit.
        opening = [para(f'{label}    {marks_label}', section), para(instruction, small)]
        for index, item in enumerate(items, 1):
            block = opening if index == 1 else []
            if isinstance(item, dict):
                suffix = "" if uniform else f"  [{int(item.get('marks', marks))} marks]"
                block.append(question_text(f"{index}. {item['text']}{suffix}"))
                options = [question_text(f"({chr(65 + i)}) {option}", small) for i, option in enumerate(item['options'])]
                option_table = Table([options[:2], options[2:]], colWidths=[88 * mm, 88 * mm], splitInRow=1)
                option_table.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 8)]))
                block.extend([option_table, Spacer(1, 2 * mm)])
            else:
                q_marks = structured[index - 1].get('marks', marks) if index - 1 < len(structured) and isinstance(structured[index - 1], dict) else marks
                suffix = "" if uniform else f"  [{int(q_marks)} marks]"
                block.append(question_text(f'{index}. {item}{suffix}'))
            story.append(KeepTogether(block))

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return stream.getvalue()


def _render_urdu_bilingual_pdf(paper: dict, branding: dict) -> bytes:
    """Render RTL Urdu Nastaliq & mixed bilingual A4 PDF using PyMuPDF Story (HarfBuzz + FriBidi)."""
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

    def numbered(label, text):
        if contains_urdu(text):
            return f'<div class="q-item" dir="rtl"><span class="ltr">{label}</span> {format_question_html(text)}</div>'
        return f'<div class="q-item ltr" dir="ltr">{label} {format_question_html(text)}</div>'

    sections_html = []
    if paper.get('mcqs'):
        mcq_tot, _ = _section_stats(paper['mcqs'], paper['mcqs'], paper['mcqMarks'], paper.get('mcqTotalMarks'))
        m_rule = rules.get('mcq')
        m_attempt = ''
        if m_rule and not m_rule.get('compulsory', True):
            m_attempt = f' · <span class="ltr">Attempt any {int(m_rule["attempt_count"])} of {len(paper["mcqs"])}</span>'
        sec_title = f'حصہ معروضی · <span class="ltr">SECTION A — {mcq_tot} marks</span>{m_attempt}'
        blocks = [f'<div class="sec-head">{sec_title}</div>']
        for idx, q in enumerate(paper['mcqs'], 1):
            opts = q['options']
            blocks.append(
                '<div class="q-block">'
                + numbered(f'{idx}.', q["text"]) +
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
        ('short', 'حصہ انشائیہ (مختصر سوالات)', 'SECTION B', paper.get('shorts') or [], paper.get('short_items') or [], paper['shortMarks'], paper.get('shortTotalMarks')),
        ('long', 'حصہ انشائیہ (تفصیلی سوالات)', 'SECTION C - LONG QUESTIONS', paper.get('longs') or [], paper.get('long_items') or [], paper['longMarks'], paper.get('longTotalMarks')),
    ]:
        if not items:
            continue
        sec_rule = rules.get(kind_key)
        tot, _ = _section_stats(items, structured, marks, explicit_total)
        attempt_note = ''
        if sec_rule and not sec_rule.get('compulsory', True):
            attempt_note = f' · <span class="ltr">Attempt any {int(sec_rule["attempt_count"])} of {len(items)}</span>'
        blocks = [f'<div class="sec-head">{ur_label} · <span class="ltr">{en_label} — {tot} marks</span>{attempt_note}</div>']
        for idx, q_text in enumerate(items, 1):
            blocks.append(numbered(f'{idx}.', q_text))
        sections_html.append('<div class="q-block">' + ''.join(blocks[:2]) + '</div>' + ''.join(blocks[2:]))

    inst_cls = 'subline' if contains_urdu(instructions) else 'inst-ltr'
    body_html = (
        '<div class="hdr">'
        f'<div class="school" dir="{"rtl" if contains_urdu(branding["display_name"]) else "ltr"}">{format_bidi_html(branding["display_name"])}</div>'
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
    content_rect = pymupdf.Rect(42, 42, mediabox.width - 42, mediabox.height - 54)
    more = 1
    while more:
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
                # Blend image transparency softly via Pillow so it remains faint on print.
                from PIL import Image as PILImage
                with PILImage.open(BytesIO(wm_bytes), formats=("PNG", "JPEG", "WEBP")) as im:
                    rgba = im.convert('RGBA')
                    alpha = rgba.getchannel('A').point(lambda px: int(px * branding['watermark_opacity']))
                    rgba.putalpha(alpha)
                    faint_buf = BytesIO()
                    rgba.save(faint_buf, format='PNG')
                    page.insert_image(rect, stream=faint_buf.getvalue(), keep_proportion=True, overlay=False)

        # Header logo on page 1.
        if idx == 1 and branding['logo_bytes']:
            logo_rect = pymupdf.Rect(42, 16, 132, 46)
            page.insert_image(logo_rect, stream=branding['logo_bytes'], keep_proportion=True)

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

    out_bytes = pdf_doc.tobytes(garbage=3, deflate=True)
    pdf_doc.close()
    return out_bytes


def paper_pdf(paper: dict) -> bytes:
    """Export an A4 student paper PDF (never contains answer keys)."""
    branding = _resolve_branding(paper)
    if is_rtl_or_urdu_paper(paper):
        return _render_urdu_bilingual_pdf(paper, branding)
    return _render_english_reportlab_pdf(paper, branding)

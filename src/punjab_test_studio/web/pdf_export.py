"""Branded A4 papers with embedded fonts and a light watermark on every page."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                TableStyle, KeepTogether, Image, PageBreak, CondPageBreak)

ROOT = Path(__file__).resolve().parents[1]
LOGO = ROOT / 'web/static/img/test-studio-logo.png'
_logo_width, _logo_height = ImageReader(str(LOGO)).getSize()
LOGO_RATIO = _logo_height / _logo_width
for name, file in [('Noto', 'NotoSans-Regular.ttf'), ('NotoBold', 'NotoSans-Bold.ttf')]:
    pdfmetrics.registerFont(TTFont(name, str(ROOT / 'data/fonts' / file)))
pdfmetrics.registerFontFamily('Noto', normal='Noto', bold='NotoBold', italic='Noto', boldItalic='NotoBold')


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


def paper_pdf(paper):
    stream = BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=A4, rightMargin=17*mm,
        leftMargin=17*mm, topMargin=14*mm, bottomMargin=20*mm,
        title=f"{paper['clsLabel']} {paper['subject']} - ITONIX Test Studio",
        author='Itonix Solutions')
    normal = ParagraphStyle('body', fontName='Noto', fontSize=10, leading=15, spaceAfter=6)
    small = ParagraphStyle('small', parent=normal, fontSize=8, leading=12)
    centered = ParagraphStyle('center', parent=normal, alignment=TA_CENTER)
    heading = ParagraphStyle('heading', parent=centered, fontName='NotoBold', fontSize=17, leading=23)
    section = ParagraphStyle('section', parent=normal, fontName='NotoBold', fontSize=10,
        leading=16, spaceBefore=12, spaceAfter=8, keepWithNext=True,
        backColor=colors.HexColor('#eef2f0'), borderPadding=7)

    def para(text, style=normal):
        return Paragraph(escape(str(text)).replace('\n', '<br/>'), style)

    def on_page(canvas, document):
        canvas.saveState()
        canvas.setFillAlpha(0.055)
        watermark_width = 150*mm
        watermark_height = watermark_width * LOGO_RATIO
        canvas.drawImage(str(LOGO), (A4[0]-watermark_width)/2,
                         (A4[1]-watermark_height)/2, width=watermark_width,
                         height=watermark_height, preserveAspectRatio=True, mask='auto')
        canvas.restoreState()
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor('#102f2d'))
        canvas.line(17*mm, 15*mm, A4[0]-17*mm, 15*mm)
        canvas.setFont('Noto', 7)
        if document.page > 1:
            canvas.drawString(17*mm, A4[1]-9*mm, f"{paper['clsLabel']} | {paper['subject']} | {paper['board']}")
        canvas.setFillColor(colors.HexColor('#102f2d'))
        canvas.drawString(17*mm, 11*mm, 'ITONIX Test Studio | by Itonix Solutions | Practice assessment')
        canvas.drawRightString(A4[0]-17*mm, 11*mm, f'Page {document.page}')
        canvas.restoreState()

    header = Table([[Image(str(LOGO), width=65*mm, height=65*mm*LOGO_RATIO),
                     para('ASSESSMENT SERIES\n' + paper['board'], small)]], colWidths=[112*mm, 64*mm])
    header.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LINEBELOW', (0, 0), (-1, -1), 1, colors.HexColor('#102f2d'))]))
    ver_line = f" | VERSION {paper['version_label']}" if paper.get('version_label') else ""
    year_line = f" | {paper['exam_year']}" if paper.get('exam_year') else ""
    story = [header, Spacer(1, 6*mm), para(paper['school'].upper(), centered),
        para(paper['subject'].upper() + ver_line, heading),
        para(paper['title'] + ' | ' + paper['clsLabel'] + year_line, centered),
        para('Practice assessment | ' + paper['medium'], centered), Spacer(1, 3*mm)]
    meta = Table([[para(f"Time: {paper['time']} minutes"), para(f"Total marks: {paper['marks']}")]], colWidths=[110*mm, 66*mm])
    meta.setStyle(TableStyle([('LINEABOVE', (0, 0), (-1, -1), .6, colors.black), ('LINEBELOW', (0, 0), (-1, -1), .6, colors.black)]))
    instructions = paper.get('instructions') or (
        'Attempt all questions. Choose one correct option per MCQ. '
        'Write answers on a separate answer sheet. Marks are indicated for each section.'
    )
    story += [meta, Spacer(1, 5*mm), para('Name: _______________________    Roll no.: ______________    Date: __________', small),
        para('Instructions: ' + instructions, small)]
    rules = paper.get('section_rules') or {}
    for kind_key, label, items, structured, marks, explicit_total, instruction in [
        ('mcq', 'SECTION A - OBJECTIVE', paper['mcqs'], paper['mcqs'], paper['mcqMarks'], paper.get('mcqTotalMarks'), 'Choose the correct answer.'),
        ('short', 'SECTION B - SHORT ANSWERS', paper['shorts'], paper.get('short_items') or [], paper['shortMarks'], paper.get('shortTotalMarks'), 'Give brief answers to all questions.'),
        ('long', 'SECTION C - EXTENDED ANSWERS', paper['longs'], paper.get('long_items') or [], paper['longMarks'], paper.get('longTotalMarks'), 'Answer all questions in detail. Show working or diagrams where appropriate.')]:
        if not items:
            continue
        if label.startswith("SECTION B") and paper["mcqs"]:
            story.append(PageBreak())
        else:
            story.append(CondPageBreak(60*mm))
        sec_rule = rules.get(kind_key)
        total_sec, uniform = _section_stats(items, structured, marks, explicit_total)
        if sec_rule and not sec_rule.get('compulsory', True):
            marks_label = f"(Attempt any {sec_rule['attempt_count']} of {len(items)}: {sec_rule['attempt_count']} x {sec_rule['marks_each']} = {total_sec} marks)"
            instruction = f"Attempt any {sec_rule['attempt_count']} out of {len(items)} questions."
        else:
            marks_label = f"({len(items)} x {marks} = {total_sec} marks)" if uniform else f"({total_sec} marks)"
        story += [para(f'{label}    {marks_label}', section), para(instruction, small)]
        for index, item in enumerate(items, 1):
            if isinstance(item, dict):
                suffix = "" if uniform else f"  [{int(item.get('marks', marks))} marks]"
                question = [para(f"{index}. {item['text']}{suffix}")]
                options = [para(f"({chr(65+i)}) {option}", small) for i, option in enumerate(item['options'])]
                option_table = Table([options[:2], options[2:]], colWidths=[88*mm, 88*mm])
                option_table.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 8)]))
                story += [KeepTogether(question + [option_table, Spacer(1, 3*mm)])]
            else:
                q_marks = structured[index - 1].get('marks', marks) if index - 1 < len(structured) and isinstance(structured[index - 1], dict) else marks
                suffix = "" if uniform else f"  [{int(q_marks)} marks]"
                story.append(para(f'{index}. {item}{suffix}'))
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return stream.getvalue()

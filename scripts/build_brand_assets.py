"""Build the original ITONIX Test Studio vector identity and transparent PNGs.

Optional design-time dependencies: fonttools, pymupdf (not needed to run the app).
Typography uses the repository's licensed Noto Sans; SVG lettering is outlined.
"""
from pathlib import Path

import pymupdf
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'src/punjab_test_studio/web/static/img'
FONTS = ROOT / 'src/punjab_test_studio/data/fonts'
INK = '#102F2D'
GOLD = '#E8B85C'
GOLD_TYPE = '#A87523'
MUTED = '#627772'
FONT = TTFont(FONTS / 'NotoSans-Bold.ttf')
REGULAR = TTFont(FONTS / 'NotoSans-Regular.ttf')


def lettering(text, x, y, size, color, font=FONT, tracking=0):
    glyphs = font.getGlyphSet()
    cmap = font.getBestCmap()
    scale = size / font['head'].unitsPerEm
    pen = SVGPathPen(glyphs)
    for char in text:
        glyph = glyphs[cmap[ord(char)]]
        glyph.draw(TransformPen(pen, (scale, 0, 0, -scale, x, y)))
        x += glyph.width * scale + tracking
    return f'<path fill="{color}" d="{pen.getCommands()}"/>', x


def symbol():
    return f'''<rect x="5" y="5" width="86" height="86" rx="24" fill="{INK}"/>
<g fill="none" stroke="{GOLD}" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round">
<path d="M40 72H30a4 4 0 0 1-4-4V28a4 4 0 0 1 4-4h24l13 13v8"/>
<path d="M53 25v13h13M36 43h12M36 52h9"/>
<path d="m44 64 9 9 20-23" stroke-width="5.4"/>
</g>'''


def svg(body, width, height):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="brand-title">
<title id="brand-title">ITONIX Test Studio — by ITONIX Solutions</title>
<desc>Gold assessment sheet and checkmark on a deep green rounded square.</desc>
{body}</svg>'''


def save(name, content, raster=True):
    (ASSETS / (name + '.svg')).write_text(content, encoding='utf-8', newline='\n')
    if raster:
        with pymupdf.open(stream=content.encode(), filetype='svg') as source:
            with pymupdf.open(stream=source.convert_to_pdf(), filetype='pdf') as document:
                document[0].get_pixmap(matrix=pymupdf.Matrix(3, 3), alpha=True).save(ASSETS / (name + '.png'))


if __name__ == '__main__':
    for name, foreground, subtitle in [('test-studio-logo', INK, MUTED),
                                       ('test-studio-logo-light', '#FFFFFF', '#DCE7E2')]:
        first, end = lettering('ITONIX', 112, 49, 36, foreground, tracking=-.5)
        second, end = lettering('Test Studio', end + 12, 49, 34,
                                GOLD_TYPE if foreground == INK else GOLD, tracking=-.6)
        byline, _ = lettering('BY ITONIX SOLUTIONS', 114, 76, 11, subtitle, font=REGULAR, tracking=2.4)
        save(name, svg(symbol() + first + second + byline, round(end + 8), 96))
    save('test-studio-mark', svg(symbol(), 96, 96))
    save('favicon', svg(symbol(), 96, 96), raster=False)
    print('Built outlined SVG wordmarks, transparent PNGs and the matching favicon.')

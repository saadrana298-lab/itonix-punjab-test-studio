# ITONIX Test Studio identity

The product name is **ITONIX Test Studio**. The parent-company credit is
**By Itonix Solutions**. The design follows the product-family treatment at
https://voice.itonixsolutions.com: a compact symbol, bold product wordmark,
deep green, warm gold and clear company attribution.

The original assessment-sheet/checkmark symbol identifies paper preparation and
review. It is supplied as scalable SVG with outlined lettering and as transparent
PNG for PDF rendering. No external fonts, scripts or image services are required
at runtime. The lettering uses the bundled Noto Sans fonts under their included
license in `src/punjab_test_studio/data/fonts/LICENSE.txt`.

## Assets

All assets are in `src/punjab_test_studio/web/static/img/`:

- `test-studio-logo.svg` / `.png`: primary wordmark for light backgrounds.
- `test-studio-logo-light.svg` / `.png`: reverse wordmark for dark backgrounds.
- `test-studio-mark.svg` / `.png`: standalone icon.
- `favicon.svg`: matching compact browser icon.

Preserve proportions. Do not stretch or place the primary dark wordmark on dark
backgrounds. At small sizes use the icon instead of shrinking the full wordmark.
Keep space around the mark at least equal to the document-fold width. PDFs use
the primary wordmark at 5.5% opacity as a light watermark on every page.

## Palette

| Role | Hex |
| --- | --- |
| Deep green | `#102F2D` |
| Gold symbol and accents | `#E8B85C` |
| Gold wordmark on light surfaces | `#A87523` |
| Secondary text | `#627772` |

## Rebuild

The identity is authored as vector geometry and font outlines, not a bitmap
mockup. To regenerate assets, install the optional design dependencies
`fonttools` and `pymupdf`, then run `python scripts/build_brand_assets.py`.
These dependencies are not required by the deployed application.

Existing Python module names, storage identifiers and Git/Vercel connections
remain compatible with installed copies and saved data. Visible product labels
and new paper defaults use ITONIX Test Studio. Existing saved papers retain their
original school/title fields.

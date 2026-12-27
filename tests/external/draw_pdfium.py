"""PDFium in a process of its own: `info FILE`, or `draw FILE DPI PREFIX PAGE...` (from 1)."""

import json
import sys

import pypdfium2 as pdfium

command, path, *rest = sys.argv[1:]
try:
    doc = pdfium.PdfDocument(path)
    total = len(doc)
except pdfium.PdfiumError as e:
    print("error", e)
    sys.exit(1)

if command == "info":
    pages = sorted({1, min(2, total), (total + 1) // 2, total} - {0})
    sides = []
    for n in pages:
        try:
            sides.append(max(doc.get_page_size(n - 1)))
        except pdfium.PdfiumError:
            pass
    print(json.dumps({"total": total, "pages": pages, "side": max(sides, default=0)}))
    sys.exit()

dpi, prefix, *pages = rest
try:
    doc.init_forms()
except pdfium.PdfiumError:
    pass
for n in map(int, pages):
    try:
        bitmap = doc[n - 1].render(scale=float(dpi) / 72, may_draw_forms=True)
        bitmap.to_pil().convert("RGB").save(f"{prefix}-{n}.png", compress_level=1)
    except (pdfium.PdfiumError, IndexError, ValueError) as e:
        print("failed", n, e)

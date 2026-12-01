"""Temporary CI probe (PR #22): export the UTF-8 sample song to PDF and
dump what is in it. Writes into the folder given as argv[1]."""
import json
import os
import re
import sys
import zlib

import test_song  # sets QT_QPA_FONTDIR on Windows, like the tests
from PyQt6 import QtWidgets, QtGui

out = os.path.abspath(sys.argv[1])
os.makedirs(out, exist_ok=True)
case = test_song.TestUtf8CopyAndExport("test_export_single_pdf_keeps_unicode_text")
case.setUpClass()
case.setUp()
pdf = os.path.join(out, "sample.pdf")
case.app.exportToSinglePdf(pdf)
report = {
    "platform": sys.platform,
    "qpa": QtGui.QGuiApplication.platformName(),
    "lyrics_font": case.app.lyrics_font_metrics.fontMetrics().__class__.__name__
    if hasattr(case.app.lyrics_font_metrics, "fontMetrics") else None,
    "families_count": len(QtGui.QFontDatabase.families()),
}
from PyQt6.QtPdf import QPdfDocument
doc = QPdfDocument(None)
doc.load(pdf)
report["pages"] = doc.pageCount()
report["qtpdf_text"] = [doc.getAllText(p).text() for p in range(doc.pageCount())]
from PyQt6.QtCore import QSize
image = doc.render(0, QSize(1224, 1584))
image.save(os.path.join(out, "page1.png"))
doc.close()
with open(pdf, "rb") as fh:
    raw = fh.read()
report["bytes"] = len(raw)
report["basefonts"] = sorted(set(m.decode("latin-1") for m in re.findall(rb"/BaseFont\s*/([^\s/\[<>]+)", raw)))
report["font_subtypes"] = sorted(set(m.decode() for m in re.findall(rb"/Subtype\s*/(Type0|Type1|Type3|TrueType|CIDFontType0|CIDFontType2)", raw)))
report["tounicode_count"] = raw.count(b"/ToUnicode")
streams = []
for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
    data = m.group(1)
    try:
        data = zlib.decompress(data)
    except Exception:
        pass
    if b"BT" in data and (b"Tj" in data or b"TJ" in data):
        streams.append(data)
report["text_streams"] = len(streams)
dumps = []
for i, data in enumerate(streams):
    text = data.decode("latin-1")
    report.setdefault("ops", []).append({
        "BT": text.count("BT\n") + text.count("BT "),
        "Tj": len(re.findall(r"\)\s*Tj|>\s*Tj", text)),
        "TJ": len(re.findall(r"\]\s*TJ", text)),
        "Tr": sorted(set(re.findall(r"(\d+)\s+Tr", text))),
        "Tf": sorted(set(re.findall(r"/(\S+)\s+[\d.]+\s+Tf", text))),
    })
    with open(os.path.join(out, "stream%d.txt" % i), "w", encoding="utf-8") as fh:
        fh.write(text)
# Every CMap (ToUnicode) decompressed, so the glyph -> Unicode map can be read.
for i, m in enumerate(re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S)):
    try:
        data = zlib.decompress(m.group(1))
    except Exception:
        continue
    if b"beginbfchar" in data or b"beginbfrange" in data:
        with open(os.path.join(out, "cmap%d.txt" % i), "w", encoding="utf-8") as fh:
            fh.write(data.decode("latin-1"))
with open(os.path.join(out, "report.json"), "w", encoding="utf-8") as fh:
    json.dump(report, fh, ensure_ascii=False, indent=1)
print(json.dumps(report, ensure_ascii=False, indent=1))
sys.stdout.flush()
os._exit(0)

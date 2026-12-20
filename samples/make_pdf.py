#!/usr/bin/env python3
"""Rebuild samples/before.pdf from samples/before.txt (needs reportlab)."""
import sys
from pathlib import Path
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

src = Path(__file__).with_name("before.txt")
dst = Path(sys.argv[1]) if len(sys.argv) > 1 else src.with_suffix(".pdf")
c = canvas.Canvas(str(dst), pagesize=letter)
y = 740
for line in src.read_text(encoding="utf-8").split("\n"):
    if not line.strip():
        y -= 8
        continue
    c.setFont("Helvetica", 8)
    c.drawString(40, y, line)
    y -= 12
c.save()
print(dst)

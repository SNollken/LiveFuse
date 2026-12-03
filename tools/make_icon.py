import os, struct
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QImage, QPainter, QColor, QFont, QLinearGradient, QPen, QPainterPath

out = Path(__file__).resolve().parents[1] / "assets"
out.mkdir(exist_ok=True)

def draw(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r = size * 0.18
    rect = QRectF(size * 0.06, size * 0.06, size * 0.88, size * 0.88)
    grad = QLinearGradient(0, 0, 0, size)
    grad.setColorAt(0, QColor("#e04b67"))
    grad.setColorAt(1, QColor("#ab2943"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    path = QPainterPath()
    path.addRoundedRect(rect, r, r)
    p.drawPath(path)
    p.setPen(QPen(QColor(255, 255, 255, 45), max(1, size * 0.02)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(rect.adjusted(size * 0.01, size * 0.01, -size * 0.01, -size * 0.01), r * 0.95, r * 0.95)
    font = QFont("Segoe UI", int(size * 0.34))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("#ffffff"))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, "LF")
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 55))
    bp = QPainterPath()
    cx, cy, s = size * 0.72, size * 0.28, size * 0.09
    bp.moveTo(cx, cy - s * 1.2)
    bp.lineTo(cx - s * 0.7, cy + s * 0.1)
    bp.lineTo(cx + s * 0.1, cy + s * 0.1)
    bp.lineTo(cx - s * 0.2, cy + s * 1.3)
    bp.lineTo(cx + s * 0.8, cy - s * 0.1)
    bp.lineTo(cx, cy - s * 0.1)
    bp.closeSubpath()
    p.drawPath(bp)
    p.end()
    return img

sizes = [256, 128, 64, 48, 32, 16]
pngs = []
for s in sizes:
    path = out / f"livefuse_{s}.png"
    draw(s).save(str(path))
    pngs.append((s, path.read_bytes()))

count = len(pngs)
header = struct.pack("<HHH", 0, 1, count)
entries = b""
data = b""
offset = 6 + 16 * count
for s, buf in pngs:
    w = 0 if s == 256 else s
    h = 0 if s == 256 else s
    entries += struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(buf), offset)
    data += buf
    offset += len(buf)
(out / "livefuse.ico").write_bytes(header + entries + data)
print(out / "livefuse.ico")

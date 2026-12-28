"""Draw the app icon: python packaging/make_icon.py (needs PySide6)."""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
)

app = QGuiApplication([])
image = QImage(1024, 1024, QImage.Format_ARGB32)
image.fill(Qt.transparent)
p = QPainter(image)
p.setRenderHint(QPainter.Antialiasing)

tile = QLinearGradient(0, 100, 0, 924)
tile.setColorAt(0, QColor("#2f5f8a"))
tile.setColorAt(1, QColor("#173450"))
p.setPen(Qt.NoPen)
p.setBrush(tile)
p.drawRoundedRect(QRectF(100, 100, 824, 824), 185, 185)

silver = QLinearGradient(260, 220, 764, 804)
silver.setColorAt(0, QColor("#ffffff"))
silver.setColorAt(0.5, QColor("#c9d1d8"))
silver.setColorAt(1, QColor("#8f9ba6"))
p.setBrush(silver)
p.drawEllipse(QPointF(512, 512), 300, 300)
p.setBrush(Qt.NoBrush)
p.setPen(QPen(QColor("#7b8894"), 12))
p.drawEllipse(QPointF(512, 512), 256, 256)

font = QFont("DejaVu Serif")
font.setBold(True)
font.setPixelSize(340)
path = QPainterPath()
path.addText(0, 0, font, "A")
path.translate(QPointF(512, 512) - path.boundingRect().center())
p.fillPath(path, QColor("#1d3f60"))
p.end()
image.save(str(Path(__file__).with_name("icon.png")))

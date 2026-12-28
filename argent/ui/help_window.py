"""The user manual, inside the app."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QTextCursor
from PySide6.QtWidgets import QDialog, QLineEdit, QTextBrowser, QVBoxLayout

IMAGE_WIDTH = 720


def manual_path() -> Optional[Path]:
    """The manual next to the source, or inside the packaged app. A pip
    installation has none."""
    roots = [Path(__file__).resolve().parents[2]]
    if hasattr(sys, "_MEIPASS"):
        roots.insert(0, Path(sys._MEIPASS))
    for root in roots:
        path = root / "manuals" / "argent-user-manual.md"
        if path.is_file():
            return path
    return None


def _slug(heading: str) -> str:
    """The anchor GitHub gives a heading; the manual's contents use these."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


class ManualView(QTextBrowser):
    def __init__(self, path: Path):
        super().__init__()
        self.folder = path.parent
        self.setOpenLinks(False)
        self.anchorClicked.connect(self.follow)
        self.setMarkdown(path.read_text(encoding="utf-8"))

    def loadResource(self, kind, url: QUrl):
        path = (self.folder / url.path()).resolve()
        if path.suffix == ".png" and path.is_file():
            image = QImage(str(path))
            if image.width() > IMAGE_WIDTH:
                image = image.scaledToWidth(IMAGE_WIDTH, Qt.SmoothTransformation)
            return image
        return super().loadResource(kind, url)

    def follow(self, url: QUrl):
        if url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)
            return
        block = self.document().begin()
        while block.isValid():
            if block.blockFormat().headingLevel() and _slug(block.text()) == url.fragment():
                self.moveCursor(QTextCursor.End)  # so the heading lands on top
                self.setTextCursor(QTextCursor(block))
                return
            block = block.next()


class HelpWindow(QDialog):
    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Argent User Manual")
        self.resize(820, 700)
        v = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find in the manual, then press Return")
        self.search.setClearButtonEnabled(True)
        self.search.returnPressed.connect(self.find_next)
        self.view = ManualView(path)
        v.addWidget(self.search)
        v.addWidget(self.view)

    def find_next(self):
        text = self.search.text()
        if text and not self.view.find(text):
            self.view.moveCursor(QTextCursor.Start)  # wrap around
            self.view.find(text)

    def keyPressEvent(self, event):
        # Return searches; it must not close the window
        if event.key() not in (Qt.Key_Return, Qt.Key_Enter):
            super().keyPressEvent(event)

"""Small pieces used by several windows."""

from __future__ import annotations

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QComboBox, QDateEdit


def category_label(category) -> str:
    """category is a row of Repository.categories()."""
    return (f"{category['parent_name']} : {category['name']}"
            if category["parent_name"] else category["name"])


def category_combo(repo, selected=None, none_label: str = "Uncategorized") -> QComboBox:
    combo = QComboBox()
    combo.addItem(none_label, None)
    for c in repo.categories():
        combo.addItem(category_label(c), c["id"])
    select(combo, selected)
    return combo


def account_combo(repo, selected=None, none_label: str = "") -> QComboBox:
    """The open accounts, and the selected one even if it is closed."""
    combo = QComboBox()
    if none_label:
        combo.addItem(none_label, None)
    for a in repo.accounts(include_archived=True):
        if not a["archived"] or a["id"] == selected:
            combo.addItem(a["name"], a["id"])
    select(combo, selected)
    return combo


def select(combo: QComboBox, data) -> None:
    """Choose the item with this data, or the first one."""
    combo.setCurrentIndex(max(combo.findData(data), 0))


def date_edit(iso: str = "") -> QDateEdit:
    """A date field, showing today if no date is given."""
    edit = QDateEdit()
    edit.setDisplayFormat("yyyy-MM-dd")
    edit.setDate(QDate.fromString(iso, "yyyy-MM-dd") if iso else QDate.currentDate())
    edit.setCalendarPopup(True)
    return edit


def iso_date(edit: QDateEdit) -> str:
    return edit.date().toString("yyyy-MM-dd")

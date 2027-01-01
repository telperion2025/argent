# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Category manager dialog: add, rename and delete categories."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTreeWidget, QTreeWidgetItem,
    QPushButton, QMessageBox, QInputDialog, QLineEdit, QComboBox, QDialogButtonBox,
)


class CategoriesDialog(QDialog):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.setWindowTitle("Categories")
        self.resize(420, 500)

        v = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Category", "Type"])
        self.tree.itemSelectionChanged.connect(self._on_select)
        v.addWidget(self.tree)

        buttons = QHBoxLayout()
        self.btn_add = QPushButton("Add Subcategory…")
        self.btn_add_root = QPushButton("Add Top-Level…")
        self.btn_rename = QPushButton("Rename…")
        self.btn_delete = QPushButton("Delete")
        self.btn_add.clicked.connect(self.add_child)
        self.btn_add_root.clicked.connect(self.add_root)
        self.btn_rename.clicked.connect(self.rename)
        self.btn_delete.clicked.connect(self.delete)
        for b in (self.btn_add, self.btn_add_root, self.btn_rename, self.btn_delete):
            buttons.addWidget(b)
        v.addLayout(buttons)

        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        v.addWidget(close)

        self._reload()

    def _reload(self):
        self.tree.clear()
        self._items = {}
        cats = self.repo.categories()
        # pass 1: roots, pass 2: children (parents may sort after children
        # alphabetically, so a single loop silently dropped some children)
        for cat in cats:
            if cat["parent_id"] is None:
                item = QTreeWidgetItem(self.tree, [
                    cat["name"], "Income" if cat["income"] else "Expense"
                ])
                item.setData(0, Qt.UserRole, cat["id"])
                self._items[cat["id"]] = item
        for cat in cats:
            if cat["parent_id"] is not None:
                parent_item = self._items.get(cat["parent_id"])
                if parent_item is None:
                    continue
                item = QTreeWidgetItem(parent_item, [cat["name"], ""])
                item.setData(0, Qt.UserRole, cat["id"])
                self._items[cat["id"]] = item
        self.tree.expandAll()

    def _selected_id(self):
        items = self.tree.selectedItems()
        if not items:
            return None
        return items[0].data(0, Qt.UserRole)

    def _on_select(self):
        has = self._selected_id() is not None
        self.btn_rename.setEnabled(has)
        self.btn_delete.setEnabled(has)
        self.btn_add.setEnabled(has)

    def add_child(self):
        parent_id = self._selected_id()
        if parent_id is None:
            return
        name, ok = QInputDialog.getText(self, "Add Subcategory", "Name:")
        if not ok or not name.strip():
            return
        parent = self.repo.conn.execute(
            "SELECT income FROM categories WHERE id = ?", (parent_id,)
        ).fetchone()
        try:
            self.repo.conn.execute(
                "INSERT INTO categories (name, parent_id, income) VALUES (?, ?, ?)",
                (name.strip(), parent_id, parent["income"]),
            )
        except Exception:
            self.repo.conn.rollback()
            QMessageBox.warning(self, "Categories",
                                "A category with that name already exists there.")
            return
        self.repo.conn.commit()
        self._reload()

    def add_root(self):
        name, ok = QInputDialog.getText(self, "Add Top-Level Category", "Name:")
        if not ok or not name.strip():
            return
        kind, ok = QInputDialog.getItem(
            self, "Add Top-Level Category", "Type:", ["Expense", "Income"]
        )
        if not ok:
            return
        try:
            self.repo.conn.execute(
                "INSERT INTO categories (name, parent_id, income) VALUES (?, NULL, ?)",
                (name.strip(), 1 if kind == "Income" else 0),
            )
        except Exception:
            self.repo.conn.rollback()
            QMessageBox.warning(self, "Categories",
                                "A category with that name already exists.")
            return
        self.repo.conn.commit()
        self._reload()

    def rename(self):
        cat_id = self._selected_id()
        if cat_id is None:
            return
        old = self.repo.conn.execute(
            "SELECT name FROM categories WHERE id = ?", (cat_id,)
        ).fetchone()["name"]
        name, ok = QInputDialog.getText(self, "Rename Category", "New name:", QLineEdit.Normal, old)
        if not ok or not name.strip():
            return
        try:
            self.repo.conn.execute(
                "UPDATE categories SET name = ? WHERE id = ?",
                (name.strip(), cat_id),
            )
        except Exception:
            self.repo.conn.rollback()
            QMessageBox.warning(self, "Categories",
                                "A category with that name already exists.")
            return
        self.repo.conn.commit()
        self._reload()

    def delete(self):
        cat_id = self._selected_id()
        if cat_id is None:
            return
        in_use = self.repo.conn.execute(
            "SELECT COUNT(*) AS n FROM transactions WHERE category_id = ?", (cat_id,)
        ).fetchone()["n"]
        children = self.repo.conn.execute(
            "SELECT COUNT(*) AS n FROM categories WHERE parent_id = ?", (cat_id,)
        ).fetchone()["n"]
        # payee memories and bill assignments also reference categories (FKs)
        payee_refs = self.repo.conn.execute(
            "SELECT COUNT(*) AS n FROM payees WHERE last_category_id = ?", (cat_id,)
        ).fetchone()["n"]
        bill_refs = self.repo.conn.execute(
            "SELECT COUNT(*) AS n FROM bills WHERE category_id = ?", (cat_id,)
        ).fetchone()["n"]
        budget_refs = self.repo.conn.execute(
            "SELECT COUNT(*) AS n FROM budgets WHERE category_id = ?", (cat_id,)
        ).fetchone()["n"]
        split_refs = self.repo.conn.execute(
            "SELECT COUNT(*) AS n FROM splits WHERE category_id = ?", (cat_id,)
        ).fetchone()["n"]
        if in_use or children or payee_refs or bill_refs or budget_refs or split_refs:
            QMessageBox.warning(
                self, "Categories",
                "This category is in use (transactions, splits, budgets, "
                "payees, bills or subcategories) and cannot be deleted."
            )
            return
        if QMessageBox.question(
            self, "Categories", "Delete this category?",
            QMessageBox.Yes | QMessageBox.No,
        ) == QMessageBox.Yes:
            try:
                self.repo.conn.execute(
                    "DELETE FROM categories WHERE id = ?", (cat_id,))
                self.repo.conn.commit()
            except Exception as e:
                # backstop: any other FK reference we missed
                self.repo.conn.rollback()
                QMessageBox.warning(
                    self, "Categories", f"Could not delete category: {e}")
                return
            self._reload()

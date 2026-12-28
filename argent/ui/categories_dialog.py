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
        # walk down from the top level, so that every category is placed after
        # its parent whatever the depth or alphabetical order
        children: dict = {}
        for cat in cats:
            children.setdefault(cat["parent_id"], []).append(cat)

        def add(parent_item, parent_id):
            for cat in children.get(parent_id, []):
                kind = ""
                if parent_id is None:
                    kind = "Income" if cat["income"] else "Expense"
                item = QTreeWidgetItem(parent_item, [cat["name"], kind])
                item.setData(0, Qt.UserRole, cat["id"])
                self._items[cat["id"]] = item
                add(item, cat["id"])

        add(self.tree, None)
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
        try:
            self.repo.add_category(name, parent_id)
        except ValueError as e:
            QMessageBox.warning(self, "Categories", str(e))
            return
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
            self.repo.add_category(name, income=kind == "Income")
        except ValueError as e:
            QMessageBox.warning(self, "Categories", str(e))
            return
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
            self.repo.rename_category(cat_id, name)
        except ValueError as e:
            QMessageBox.warning(self, "Categories", str(e))
            return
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
        loan_refs = self.repo.conn.execute(
            "SELECT COUNT(*) AS n FROM loans WHERE interest_category_id = ?", (cat_id,)
        ).fetchone()["n"]
        if (in_use or children or payee_refs or bill_refs or budget_refs
                or split_refs or loan_refs):
            QMessageBox.warning(
                self, "Categories",
                "This category is in use (transactions, splits, budgets, "
                "payees, bills, loans or subcategories) and cannot be deleted."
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

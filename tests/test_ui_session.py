"""The running app: opening, switching, restoring, undo, help and errors."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class SessionTestCase(unittest.TestCase):
    """The running app on a file of its own."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from PySide6.QtCore import QSettings
        from argent.ui.session import Session
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.settings = QSettings(str(self.dir / "settings.ini"), QSettings.IniFormat)
        self.path = self.dir / "a.money"
        self.session = Session(self.settings)
        self.addCleanup(self._close, self.session)

    @staticmethod
    def _close(session):
        session.timer.stop()
        if session.window is not None:
            session.window.close()
            session.window.deleteLater()

    def start(self, *accounts):
        self.assertTrue(self.session.start(str(self.path)))
        for name in accounts:
            self.session.window.repo.add_account(name, "checking")
        return self.session.window

    def accounts(self):
        return [a["name"] for a in self.session.window.repo.accounts()]


class TestSession(SessionTestCase):
    def test_first_start_and_last_file(self):
        win = self.start()
        self.assertIn("New Account", win.title_label.text())
        self.assertEqual(self.settings.value("last_file"), str(self.path))
        win.close()
        self.assertTrue(self.session.start(None))
        self.assertEqual(self.session.path, self.path)

    def test_last_file_that_moved_is_not_recreated(self):
        self.start()
        self.session.window.close()
        self.path.unlink()
        with patch.object(self.session, "_ask", return_value="quit") as ask:
            self.assertFalse(self.session.start(None))
        self.assertIn("moved", ask.call_args.args[1])
        self.assertFalse(self.path.exists())

    def test_second_copy_of_the_app_is_refused(self):
        from PySide6.QtWidgets import QMessageBox
        from argent.ui.session import Session
        self.start()
        second = Session(self.settings)
        self.addCleanup(self._close, second)
        with patch.object(QMessageBox, "information") as info, \
             patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.assertFalse(second.start(str(self.path)))
        info.assert_called_once()

    def test_switching_files(self):
        from PySide6.QtWidgets import QFileDialog
        first = self.start("Cheque")
        with patch.object(QFileDialog, "getSaveFileName",
                          return_value=(str(self.dir / "b"), "")):
            self.session.new_file()
        self.assertEqual(self.session.path, self.dir / "b.money")
        self.assertIsNot(self.session.window, first)
        self.assertEqual(self.accounts(), [])
        self.assertTrue(self.session.open(self.path))
        self.assertEqual(self.accounts(), ["Cheque"])

    def test_new_file_never_overwrites(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        self.start("Cheque")
        with patch.object(QFileDialog, "getSaveFileName",
                          return_value=(str(self.path), "")), \
             patch.object(QMessageBox, "warning") as warning:
            self.session.new_file()
        warning.assert_called_once()
        self.assertEqual(self.accounts(), ["Cheque"])

    def test_damaged_file_is_restored_at_startup(self):
        from argent.ui.session import RestoreDialog
        self.start("Cheque")
        self.session.window.close()   # leaves the closing backup
        self.path.write_bytes(b"garbage")

        def pick(dlg):
            self.assertEqual(dlg.list.count(), 1)
            dlg._restore()
            return True
        with patch.object(self.session, "_ask", return_value="restore"), \
             patch.object(RestoreDialog, "exec", pick):
            self.assertTrue(self.session.start(None))
        self.assertEqual(self.accounts(), ["Cheque"])

    def test_problem_dialog_offers_restore(self):
        from PySide6.QtWidgets import QMessageBox
        self.start("Cheque")
        self.session.window.close()
        self.session.window = None
        labels = []

        def answer(box):
            labels.extend(b.text() for b in box.buttons())
            box.buttons()[-1].click()
        with patch.object(QMessageBox, "exec", answer):
            self.session._ask(self.path, "problem")
        self.assertIn("Restore from Backup…", labels)
        self.assertIn("Quit", labels)

    def test_undo_delete_account(self):
        from PySide6.QtWidgets import QMessageBox
        win = self.start("Cheque")
        win._reload_accounts()
        acct = win.repo.accounts()[0]["id"]
        win.repo.add_transaction(acct, "2026-01-05", "Shop", -100, None)
        win.account_tree.setCurrentItem(win._acct_items[acct])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            win.delete_account()
        self.assertEqual(self.accounts(), [])
        self.assertEqual(win.act_undo.text(), "Undo Delete Account")
        win.act_undo.trigger()
        self.assertEqual(self.accounts(), ["Cheque"])
        self.assertEqual(win.repo.account_balance(acct), -100)
        self.assertFalse(win.act_undo.isEnabled())

    def test_undo_add_and_dialog_changes(self):
        from argent.ui.bills_window import BillsWindow
        win = self.start("Cheque")
        win._reload_accounts()
        acct = win.repo.accounts()[0]["id"]
        win.account_tree.setCurrentItem(win._acct_items[acct])
        win.payee_edit.setText("Shop")
        win.amount_edit.setText("5")
        win.add_transaction()

        def add_bills(dlg):
            dlg.bills.add_bill("Rent", "bill", "", 100, 1, acct, None)
            dlg.bills.add_bill("Phone", "bill", "", 100, 1, acct, None)
        with patch.object(BillsWindow, "exec", add_bills):
            win.show_bills()
        win.undo()
        count = "SELECT COUNT(*) FROM {}".format
        self.assertEqual(win.conn.execute(count("bills")).fetchone()[0], 0)
        self.assertEqual(win.model.rowCount(), 2)
        win.undo()
        self.assertEqual(win.model.rowCount(), 1)

    def test_restore_command(self):
        from PySide6.QtWidgets import QMessageBox
        from argent.ui.session import RestoreDialog
        self.start("Cheque")
        self.session.window.close()
        win = self.start("Extra")
        with patch.object(RestoreDialog, "exec", lambda d: d._restore() or True), \
             patch.object(QMessageBox, "information") as info:
            win.restore_backup()
        info.assert_called_once()
        self.assertEqual(self.accounts(), ["Cheque"])

    def test_unexpected_error_is_reported_and_rolled_back(self):
        from PySide6.QtWidgets import QMessageBox
        from argent.ui import session as module
        win = self.start()
        log = self.dir / "log" / "argent.log"
        import logging
        root = logging.getLogger()
        handlers, hook = list(root.handlers), sys.excepthook

        def restore():
            sys.excepthook = hook
            for h in set(root.handlers) - set(handlers):
                root.removeHandler(h)
                h.close()
        self.addCleanup(restore)
        with patch.object(module, "log_path", return_value=log), \
             patch.object(QMessageBox, "critical") as critical, \
             patch.object(sys, "__excepthook__"):
            module.install_error_handler(self.session)
            win.conn.execute("INSERT INTO accounts (name, type) VALUES ('Half', 'checking')")
            try:
                raise RuntimeError("boom")
            except RuntimeError:
                sys.excepthook(*sys.exc_info())
        critical.assert_called_once()
        self.assertIn("boom", log.read_text())
        self.assertEqual(self.accounts(), [])

    def test_manual_links_and_images(self):
        from PySide6.QtCore import QUrl
        from argent.ui.help_window import HelpWindow, _slug, manual_path
        win = HelpWindow(manual_path())
        self.addCleanup(win.close)
        headings, links, images = set(), set(), []
        block = win.view.document().begin()
        while block.isValid():
            if block.blockFormat().headingLevel():
                headings.add(_slug(block.text()))
            for span in block.textFormats():
                if span.format.anchorHref().startswith("#"):
                    links.add(span.format.anchorHref()[1:])
                if span.format.isImageFormat():
                    images.append(span.format.toImageFormat().name())
            block = block.next()
        self.assertGreater(len(links), 20)
        self.assertEqual(links - headings, set())
        self.assertGreater(len(images), 5)
        for name in images:
            self.assertFalse(win.view.loadResource(2, QUrl(name)).isNull(), name)
        win.view.follow(QUrl("#15-undo-and-backups"))
        self.assertIn("Undo and backups", win.view.textCursor().block().text())
        win.search.setText("Undo")
        win.find_next()
        self.assertEqual(win.view.textCursor().selectedText().lower(), "undo")

    def test_statement_encodings(self):
        from argent.ui.import_dialog import decode_statement
        for encoding in ("utf-8", "utf-8-sig", "cp1252"):
            self.assertEqual(decode_statement("Café\r\nR1".encode(encoding)), "Café\nR1")


if __name__ == "__main__":
    unittest.main()

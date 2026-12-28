"""The running app: which file is open, and everything around opening it."""

from __future__ import annotations

import logging
import logging.handlers
import os
import sqlite3
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import (
    QEvent, QLockFile, QObject, QSettings, QStandardPaths, Qt, QTimer,
)
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFileDialog, QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QVBoxLayout,
)

from ..core import files, money_import
from ..core.jet import JetError, JetFile, PasswordError

DEFAULT_FILE = "~/Documents/Argent/argent.money"
FILE_FILTER = "Argent file (*.money)"
MONEY_FILTER = "Microsoft Money file or backup (*.mny *.mbf)"


class RestoreDialog(QDialog):
    """Pick one of a file's automatic backups, or any other backup file."""

    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Restore from Backup")
        self.resize(460, 380)
        self.chosen: Optional[Path] = None
        v = QVBoxLayout(self)
        intro = QLabel(f"Choose the backup of {path.name} to go back to. "
                       "What you have now is kept as a separate copy.")
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.list = QListWidget()
        for backup in files.list_backups(path):
            item = QListWidgetItem(backup.label, self.list)
            item.setData(256, str(backup.path))
        self.list.setCurrentRow(0)
        v.addWidget(self.list)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.restore_button = buttons.addButton("Restore", QDialogButtonBox.AcceptRole)
        self.restore_button.setEnabled(self.list.count() > 0)
        other = buttons.addButton("Other File…", QDialogButtonBox.ActionRole)
        other.clicked.connect(self._other)
        buttons.accepted.connect(self._restore)
        buttons.rejected.connect(self.reject)
        v.addWidget(buttons)

    def _restore(self):
        item = self.list.currentItem()
        if item is not None:
            self.chosen = Path(item.data(256))
            self.accept()

    def _other(self):
        name, _ = QFileDialog.getOpenFileName(self, "Choose a Backup", "", FILE_FILTER)
        if name:
            self.chosen = Path(name)
            self.accept()


class Session(QObject):
    """Owns the open file, its lock and its window."""

    def __init__(self, settings: Optional[QSettings] = None):
        super().__init__()
        self.settings = settings or QSettings("Argent", "Argent")
        self.window = None
        self.path: Optional[Path] = None
        self.lock: Optional[QLockFile] = None
        self.requested: Optional[str] = None  # a file double-clicked at launch
        self.timer = QTimer(self)  # covers a Mac that sleeps instead of quitting
        self.timer.timeout.connect(self.daily_backup)
        self.timer.start(60 * 60 * 1000)

    # ---- Opening ----------------------------------------------------------

    def start(self, path: Optional[str]) -> bool:
        """Open the given file, else the last one used, else the default one.
        Returns False if the user chose to quit."""
        path = path or self.requested
        last = self.settings.value("last_file")
        create = True
        if not path and last:
            path, create = last, last == str(Path(DEFAULT_FILE).expanduser())
        return self.open(Path(path or DEFAULT_FILE).expanduser(), create)

    def open(self, path: Path, create: bool = False) -> bool:
        """Open a file in a window of its own, replacing the current one.
        On a problem, offers what can be done about it."""
        path = Path(os.path.abspath(path))
        if self.path and path.exists() and self.path.exists() \
                and os.path.samefile(path, self.path):
            self.window.raise_()
            self.window.activateWindow()
            return True
        while True:
            lock = self._lock(path)
            if lock is None:
                return self._offer_another("") if self.window is None else False
            try:
                conn = files.open_file(path, create)
                break
            except files.OpenError as e:
                choice = self._ask(path, str(e))
                restored = choice == "restore" and self._restore_closed(path)
                lock.unlock()
                if choice == "other":
                    return self._choose_and_open()
                if choice == "quit":
                    return False
                if restored:
                    create = False
        self._show(path, conn, lock)
        return True

    def _show(self, path: Path, conn: sqlite3.Connection, lock: QLockFile):
        from .main_window import MainWindow
        old = self.window
        if old is not None:
            self.finish()
        self.path, self.lock = path, lock
        self.window = MainWindow(str(path), conn=conn, session=self)
        self.window.show()
        self.settings.setValue("last_file", str(path))
        if old is not None:
            old.session = None  # its file is already closed
            old.close()
            old.deleteLater()
        self.daily_backup()

    def _lock(self, path: Path) -> Optional[QLockFile]:
        """Two copies of Argent on one file would overwrite each other."""
        lock = QLockFile(str(path.with_name(f".{path.name}.lock")))
        lock.setStaleLockTime(0)  # only a program that no longer runs is stale
        if lock.tryLock(0) or lock.error() != QLockFile.LockFailedError:
            return lock  # an unwritable folder is reported on opening
        _, host, _ = lock.getLockInfo()
        if host and host != _this_host():
            if QMessageBox.question(
                None, "Argent",
                f"{path.name} seems to be open on another computer ({host}). "
                "Using it on both at once can lose changes.\n\n"
                "Open it anyway? Do this only if Argent is closed there.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            ) == QMessageBox.Yes:
                lock.removeStaleLockFile()
                Path(lock.fileName()).unlink(missing_ok=True)
                lock.tryLock(0)
                return lock
            return None
        QMessageBox.information(
            None, "Argent", f"{path.name} is already open in another Argent window.")
        return None

    def _ask(self, path: Path, problem: str) -> str:
        box = QMessageBox(QMessageBox.Warning, "Argent", problem, parent=self.window)
        restore = None
        if files.list_backups(path):
            box.setInformativeText("You can go back to an automatic backup.")
            restore = box.addButton("Restore from Backup…", QMessageBox.AcceptRole)
        other = box.addButton("Open Another File…", QMessageBox.ActionRole)
        box.addButton("Cancel" if self.window else "Quit", QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if restore is not None and clicked is restore:
            return "restore"
        return "other" if clicked is other else "quit"

    def _offer_another(self, _reason: str) -> bool:
        if QMessageBox.question(
            None, "Argent", "Open a different file instead?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            return self._choose_and_open()
        return False

    def _choose_and_open(self) -> bool:
        name, _ = QFileDialog.getOpenFileName(
            self.window, "Open", str(self.path.parent if self.path else ""), FILE_FILTER)
        return bool(name) and self.open(Path(name))

    def _restore_closed(self, path: Path) -> bool:
        dlg = RestoreDialog(path, self.window)
        if not dlg.exec() or dlg.chosen is None:
            return False
        try:
            files.restore_closed_file(path, dlg.chosen)
        except (files.OpenError, OSError) as e:
            QMessageBox.warning(self.window, "Argent", f"The backup was not restored. {e}")
            return False
        return True

    # ---- Menu commands ----------------------------------------------------

    def open_other(self):
        self._choose_and_open()

    def new_file(self):
        name, _ = QFileDialog.getSaveFileName(
            self.window, "New File", str(self.path.parent / "New.money"), FILE_FILTER,
            options=QFileDialog.DontConfirmOverwrite)
        if not name:
            return
        path = Path(name if name.endswith(".money") else name + ".money")
        if path.exists():
            QMessageBox.warning(
                self.window, "Argent",
                f"{path.name} already exists. Choose another name, or use Open to open it.")
            return
        self.open(path, create=True)

    def import_money(self):
        """Bring a Microsoft Money file into a new Argent file and open it."""
        source, _ = QFileDialog.getOpenFileName(
            self.window, "Open Microsoft Money File", "", MONEY_FILTER)
        if not source:
            return
        money = self._read_money(Path(source))
        if money is None:
            return
        name, _ = QFileDialog.getSaveFileName(
            self.window, "Save as an Argent File",
            str(self.path.parent / (Path(source).stem + ".money")), FILE_FILTER,
            options=QFileDialog.DontConfirmOverwrite)
        if not name:
            return
        path = Path(name if name.endswith(".money") else name + ".money")
        if path.exists():
            QMessageBox.warning(self.window, "Argent",
                                f"{path.name} already exists. Choose another name.")
            return
        # filled beside its final place, so a failure leaves nothing behind
        part = path.with_name(f".{path.name}.part")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            part.unlink(missing_ok=True)
            conn = files.open_file(part)
            try:
                summary = money_import.import_money(money, conn)
            finally:
                conn.close()
            part.rename(path)
        except Exception as e:  # a damaged file can fail in any way
            logging.exception("Money import failed")
            part.unlink(missing_ok=True)
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self.window, "Argent",
                                f"{Path(source).name} could not be brought over. {e}")
            return
        QApplication.restoreOverrideCursor()
        if not self.open(path):
            return
        box = QMessageBox(
            QMessageBox.Information, "Argent",
            f"{Path(source).name} is now in {path.name}.\n\n"
            f"Accounts: {summary.accounts:,}\nTransactions: {summary.transactions:,}\n"
            f"Securities: {summary.securities:,}\nBills: {summary.bills:,}\n"
            f"Loans: {summary.loans:,}", parent=self.window)
        box.setInformativeText("\n\n".join(summary.notes))
        box.exec()

    def _read_money(self, path: Path) -> Optional[JetFile]:
        password = ""
        while True:
            try:
                return JetFile(path, password)
            except PasswordError as e:
                password, ok = QInputDialog.getText(
                    self.window, "Open Microsoft Money File",
                    f"{e}\nPassword:", QLineEdit.Password)
                if not ok:
                    return None
            except (JetError, OSError) as e:
                QMessageBox.warning(self.window, "Argent",
                                    f"{path.name} cannot be read. {e}")
                return None

    # ---- Backups ----------------------------------------------------------

    def daily_backup(self):
        """Also retries, and reports, a backup that failed on opening."""
        if self.path is None:
            return
        try:
            files.daily_backup(self.path)
        except (OSError, sqlite3.Error) as e:
            logging.exception("daily backup failed")
            self.window.statusBar().showMessage(f"Automatic backup failed: {e}")

    def finish(self):
        """Close the current file."""
        if self.path is None:
            return
        try:
            files.closing_backup(self.path)
        except (OSError, sqlite3.Error):
            logging.exception("closing backup failed")
        self.window.conn.close()
        self.lock.unlock()
        self.path = None

    # ---- Files opened from Finder ------------------------------------------

    def eventFilter(self, obj, event):
        if event.type() == QEvent.FileOpen and event.file():
            if self.window is None:
                self.requested = event.file()
            else:
                self.open(Path(event.file()))
            return True
        return super().eventFilter(obj, event)


def _this_host() -> str:
    from PySide6.QtCore import QSysInfo
    return QSysInfo.machineHostName()


# ---- Unexpected errors -----------------------------------------------------

def log_path() -> Path:
    return Path(QStandardPaths.writableLocation(
        QStandardPaths.AppDataLocation)) / "argent.log"


def install_error_handler(session: Session) -> None:
    """Report an unexpected error in a window instead of losing it: the app
    has no terminal when it is started by a double-click."""
    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=500_000, backupCount=1, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        logging.getLogger().addHandler(handler)
        files.make_private(path)
    except OSError:
        pass
    showing = False

    def report(kind, error, trace):
        nonlocal showing
        logging.error("unexpected error", exc_info=(kind, error, trace))
        sys.__excepthook__(kind, error, trace)
        window = session.window
        if window is not None and session.path is not None:
            window.conn.rollback()  # nothing half-done may be saved later
        if showing:
            return
        showing = True
        try:
            QMessageBox.critical(
                window, "Argent",
                "Something went wrong, and the last action was not completed. "
                "Your saved data has not been affected.\n\n"
                f"Details for whoever helps you are in:\n{path}")
        finally:
            showing = False
    sys.excepthook = report


def run(path: Optional[str] = None) -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("Argent")
    session = Session()
    install_error_handler(session)
    app.installEventFilter(session)
    app.processEvents()  # delivers a double-clicked file before one is opened
    if not session.start(path):
        sys.exit(0)
    code = app.exec()
    session.finish()
    sys.exit(code)

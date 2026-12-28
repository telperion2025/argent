"""Opening, protecting and restoring money files.

db.connect() creates and upgrades the schema of a file known to be good.
open_file() is what the app uses: it first checks the file, takes the daily
backup, and reports any problem as an OpenError the user can act on.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from . import db

BACKUP_FOLDER = "Argent Backups"
KEEP_DAILY = 30
_SQLITE_MAGIC = b"SQLite format 3\x00"


class OpenError(Exception):
    """The file cannot be opened. The message is written for the user."""


@dataclass
class Backup:
    path: Path
    label: str


# ---- Privacy ---------------------------------------------------------------

def make_private(path: str | Path) -> None:
    """Let only the owner read a file or folder. Best effort: some disks
    (USB sticks, network shares) have no permissions to set."""
    try:
        os.chmod(path, 0o700 if os.path.isdir(path) else 0o600)
    except OSError:
        pass


def _create_private(path: Path) -> None:
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))


# ---- Opening ---------------------------------------------------------------

def open_file(path: str | Path, create: bool = True,
              today: Optional[date] = None) -> sqlite3.Connection:
    """Open a money file, or create it if it does not exist and create is
    set. A good file is backed up (once a day) before anything changes it."""
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        # never replace lost data with a fresh, empty file
        if list_backups(path):
            raise OpenError(
                f"{path.name} is missing or empty, but there are backups of it.")
        if not create:
            raise OpenError(f"{path.name} is not at {path.parent} any more. "
                            "It may have been moved, renamed or deleted.")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                _create_private(path)
        except OSError as e:
            raise OpenError(f"Argent cannot create {path}: {e.strerror}.") from e
    else:
        _check(path)
        try:
            daily_backup(path, today)
        except (OSError, sqlite3.Error):
            pass  # e.g. a full disk; the window reports it, see MainWindow
    try:
        conn = db.connect(path)
    except sqlite3.Error as e:
        raise _open_error(path, e) from e
    make_private(path)
    return conn


def _open_error(path: Path, error: Exception) -> OpenError:
    text = str(error).lower()
    if "locked" in text or "busy" in text:
        return OpenError(f"{path.name} is being used by another program. "
                         "Close that program and try again.")
    if "readonly" in text or "read-only" in text or "unable to open" in text:
        return OpenError(f"Argent is not allowed to change {path.name}. "
                         "Check that the file and its folder are not read-only.")
    return OpenError(f"{path.name} is damaged and cannot be read.")


def _check(path: Path) -> None:
    """Raise OpenError unless path is an intact Argent file of a version this
    program understands."""
    try:
        with open(path, "rb") as f:
            magic = f.read(len(_SQLITE_MAGIC))
    except OSError as e:
        raise OpenError(f"Argent cannot read {path.name}: {e.strerror}.") from e
    if magic != _SQLITE_MAGIC:
        raise OpenError(f"{path.name} is not an Argent file, or it is damaged.")
    try:
        conn = sqlite3.connect(str(path))
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            state = conn.execute("PRAGMA quick_check(1)").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.Error as e:
        raise _open_error(path, e) from e
    if state != "ok":
        raise OpenError(f"{path.name} is damaged and cannot be read safely.")
    if tables and not tables & {"accounts", "accounts_new"}:
        raise OpenError(f"{path.name} was not made by Argent.")
    if version > db.SCHEMA_VERSION:
        raise OpenError(f"{path.name} was last used with a newer version of "
                        "Argent. Install the latest version to open it.")


# ---- Backups ---------------------------------------------------------------

def backup_folder(path: str | Path) -> Path:
    return Path(path).parent / BACKUP_FOLDER


def _daily_backups(path: Path) -> list[tuple[str, Path]]:
    """(ISO date, file) of each automatic daily backup, newest first."""
    pattern = re.compile(re.escape(path.stem) + r" (\d{4}-\d{2}-\d{2})\.money")
    folder = backup_folder(path)
    if not folder.is_dir():
        return []
    found = [(m.group(1), p) for p in folder.iterdir()
             if (m := pattern.fullmatch(p.name))]
    return sorted(found, reverse=True)


def list_backups(path: str | Path) -> list[Backup]:
    """Automatic backups of a money file, the most useful first."""
    path = Path(path)
    out = []
    closed = backup_folder(path) / f"{path.stem} last closed.money"
    if closed.is_file():
        when = datetime.fromtimestamp(closed.stat().st_mtime)
        out.append(Backup(closed, f"When Argent last closed, {when:%d %B %Y at %H:%M}"))
    for iso, file in _daily_backups(path):
        out.append(Backup(file, f"Start of {date.fromisoformat(iso):%A %d %B %Y}"))
    return out


def _snapshot(path: Path, name: str) -> Path:
    """Copy a money file into its backup folder, replacing name only once the
    copy is complete."""
    folder = backup_folder(path)
    folder.mkdir(exist_ok=True)
    make_private(folder)
    target = folder / name
    partial = folder / (name + ".partial")
    partial.unlink(missing_ok=True)
    _create_private(partial)
    source = sqlite3.connect(str(path))
    try:
        db.backup_database(source, partial)
    finally:
        source.close()
    os.replace(partial, target)
    return target


def _has_accounts(path: Path) -> bool:
    conn = sqlite3.connect(str(path))
    try:
        return any(
            conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
            for (table,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name IN ('accounts', 'accounts_new')").fetchall())
    finally:
        conn.close()


def daily_backup(path: str | Path, today: Optional[date] = None) -> Optional[Path]:
    """Back the file up unless that was done today. Keeps the newest
    KEEP_DAILY backups and the first of every month."""
    path = Path(path)
    name = f"{path.stem} {(today or date.today()).isoformat()}.money"
    if (backup_folder(path) / name).exists() or not _has_accounts(path):
        return None
    made = _snapshot(path, name)
    backups = _daily_backups(path)
    first_of_month = {iso[:7]: file for iso, file in backups}  # oldest wins
    for _, file in backups[KEEP_DAILY:]:
        if file not in first_of_month.values():
            file.unlink(missing_ok=True)
    return made


def closing_backup(path: str | Path) -> Optional[Path]:
    """Keep the state at the end of the session."""
    path = Path(path)
    if not _has_accounts(path):
        return None
    return _snapshot(path, f"{path.stem} last closed.money")


# ---- Restoring -------------------------------------------------------------

def _stamp() -> str:
    return f"{datetime.now():%Y-%m-%d %H%M%S}"


def restore_open_file(conn: sqlite3.Connection, path: str | Path,
                      backup: str | Path) -> Path:
    """Replace the contents of the open file with a backup's. Returns a copy
    of what was there before."""
    path, backup = Path(path), Path(backup)
    _check(backup)
    before = _snapshot(path, f"{path.stem} before restore {_stamp()}.money")
    source = sqlite3.connect(str(backup))
    try:
        db.backup_database(source, path, into=conn)
    finally:
        source.close()
    db.prepare(conn)
    return before


def restore_closed_file(path: str | Path, backup: str | Path) -> Optional[Path]:
    """Put a backup in the place of a file that cannot be opened. The old
    file is set aside, never deleted. Returns where it went."""
    path, backup = Path(path), Path(backup)
    _check(backup)
    folder = backup_folder(path)
    folder.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".restoring")
    shutil.copyfile(backup, incoming)
    make_private(incoming)
    aside = None
    if path.exists():
        aside = folder / f"{path.stem} damaged {_stamp()}.money"
        os.replace(path, aside)
    # a journal of the old file must not be applied to the restored one
    for suffix in ("-journal", "-wal", "-shm"):
        extra = Path(str(path) + suffix)
        if extra.exists():
            os.replace(extra, folder / f"{path.stem} damaged {_stamp()}.money{suffix}")
    os.replace(incoming, path)
    return aside

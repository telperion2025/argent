"""Opening, protecting, backing up, restoring and undoing."""

import datetime
import os
import sqlite3
import stat
import tempfile
import unittest
from pathlib import Path

from argent.core import db, files
from argent.core.repository import Repository
from argent.core.undo import UndoStack

DAY = datetime.date(2026, 3, 10)


class FilesCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.path = self.dir / "Dad's money.money"

    def make(self, *accounts):
        conn = files.open_file(self.path, today=DAY)
        for name in accounts:
            Repository(conn).add_account(name, "checking")
        conn.close()

    def names(self, path=None):
        conn = sqlite3.connect(path or self.path)
        try:
            return [r[0] for r in conn.execute("SELECT name FROM accounts ORDER BY name")]
        finally:
            conn.close()


class TestOpen(FilesCase):
    def assertRefused(self, text, **kwargs):
        before = self.path.read_bytes() if self.path.exists() else None
        with self.assertRaises(files.OpenError) as caught:
            files.open_file(self.path, today=DAY, **kwargs)
        self.assertIn(text, str(caught.exception))
        after = self.path.read_bytes() if self.path.exists() else None
        self.assertEqual(before, after)  # a refused file is left alone

    def test_not_a_database(self):
        self.path.write_text("hello, this is not a money file")
        self.assertRefused("not an Argent file")

    def test_damaged_database(self):
        self.make("Cheque")
        data = bytearray(self.path.read_bytes())
        data[4096:] = b"\xff" * (len(data) - 4096)
        self.path.write_bytes(data)
        self.assertRefused("damaged")
        self.assertEqual(files.list_backups(self.path), [])  # not backed up

    def test_other_programs_database(self):
        conn = sqlite3.connect(self.path)
        conn.execute("CREATE TABLE photos (id)")
        conn.close()
        self.assertRefused("not made by Argent")

    def test_newer_version(self):
        self.make("Cheque")
        conn = sqlite3.connect(self.path)
        conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
        conn.close()
        self.assertRefused("newer version")

    def test_locked(self):
        self.make("Cheque")
        conn = sqlite3.connect(self.path)
        self.addCleanup(conn.close)
        conn.execute("BEGIN EXCLUSIVE")
        self.assertRefused("used by another program")

    def test_missing_file(self):
        self.assertRefused("moved, renamed or deleted", create=False)
        # a lost file with backups must never be replaced by an empty one
        self.make("Cheque")
        files.daily_backup(self.path, DAY)
        self.path.unlink()
        self.assertRefused("there are backups")
        self.path.write_bytes(b"")
        self.assertRefused("there are backups")

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_only_the_owner_can_read(self):
        def mode(path):
            return stat.S_IMODE(os.stat(path).st_mode)
        self.make("Cheque")
        self.assertEqual(mode(self.path), 0o600)
        os.chmod(self.path, 0o644)  # as made by earlier versions
        self.make()
        self.assertEqual(mode(self.path), 0o600)
        backup = files.list_backups(self.path)[0].path
        self.assertEqual((mode(backup), mode(backup.parent)), (0o600, 0o700))


class TestBackups(FilesCase):
    def dates(self):
        return [p.stem.split()[-1] for p in
                (b.path for b in files.list_backups(self.path))]

    def test_first_opening_each_day_is_kept(self):
        self.make("Cheque")
        self.make("Savings")   # backs up the state from before this session
        self.make("Third")     # same day: keeps the first backup
        backups = files.list_backups(self.path)
        self.assertEqual(self.dates(), ["2026-03-10"])
        self.assertEqual(self.names(backups[0].path), ["Cheque"])

    def test_old_backups_are_thinned_to_one_a_month(self):
        self.make("Cheque")
        start = datetime.date(2026, 1, 1)
        stranger = files.backup_folder(self.path)
        for n in range(100):
            files.daily_backup(self.path, start + datetime.timedelta(n))
            if n == 0:
                stranger = stranger / "my own copy.money"
                stranger.write_text("keep")
        got = self.dates()
        self.assertEqual(len(got), files.KEEP_DAILY + 3)
        self.assertEqual(got[-3:], ["2026-03-01", "2026-02-01", "2026-01-01"])
        self.assertTrue(stranger.exists())

    def test_backup_is_taken_before_an_old_file_is_upgraded(self):
        conn = sqlite3.connect(self.path)
        conn.executescript(db.SCHEMA.replace(", 'investment'", ""))
        conn.execute("INSERT INTO accounts (name, type) VALUES ('Old', 'checking')")
        conn.commit()
        conn.close()
        self.make()
        backup = sqlite3.connect(files.list_backups(self.path)[0].path)
        self.addCleanup(backup.close)
        sql = backup.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'accounts'").fetchone()[0]
        self.assertNotIn("'investment'", sql)

    def test_restore_into_the_open_file(self):
        self.make("Cheque")
        conn = files.open_file(self.path, today=DAY)
        self.addCleanup(conn.close)
        repo = Repository(conn)
        repo.delete_account(repo.accounts()[0]["id"])
        repo.add_account("Wrong", "checking")
        backup = files.list_backups(self.path)[0].path
        before = files.restore_open_file(conn, self.path, backup)
        self.assertEqual([a["name"] for a in repo.accounts()], ["Cheque"])
        self.assertEqual(self.names(), ["Cheque"])
        self.assertEqual(self.names(before), ["Wrong"])
        with self.assertRaises(sqlite3.IntegrityError):  # still enforced
            conn.execute("INSERT INTO transactions (account_id, date, amount_cents)"
                         " VALUES (99, '2026-01-01', 1)")

    def test_restore_over_a_damaged_file(self):
        self.make("Cheque")
        self.make()
        self.path.write_bytes(b"garbage")
        journal = Path(f"{self.path}-journal")
        journal.write_bytes(b"old journal")
        backup = files.list_backups(self.path)[0].path
        aside = files.restore_closed_file(self.path, backup)
        self.assertEqual(aside.read_bytes(), b"garbage")
        self.assertFalse(journal.exists())
        self.assertEqual(self.names(), ["Cheque"])
        self.assertTrue(backup.exists())

    def test_damaged_backup_is_refused(self):
        self.make("Cheque")
        bad = self.dir / "bad.money"
        bad.write_text("no")
        with self.assertRaises(files.OpenError):
            files.restore_closed_file(self.path, bad)
        self.assertEqual(self.names(), ["Cheque"])


class TestUndo(FilesCase):
    def setUp(self):
        super().setUp()
        self.conn = files.open_file(self.path)
        self.addCleanup(self.conn.close)
        self.repo = Repository(self.conn)
        self.stack = UndoStack(self.conn)
        self.addCleanup(self.stack.clear)

    def add(self, name):
        with self.stack.step(f"Add {name}"):
            self.repo.add_account(name, "checking")

    def test_steps_are_undone_in_reverse(self):
        self.add("A")
        self.add("B")
        with self.stack.step("Nothing"):
            pass
        self.assertEqual(self.stack.undo(), "Add B")
        self.assertEqual(self.names(), ["A"])
        self.add("C")
        self.assertEqual(self.stack.undo(), "Add C")
        self.assertEqual(self.stack.undo(), "Add A")
        self.assertEqual(self.names(), [])
        self.assertIsNone(self.stack.undo())

    def test_change_outside_a_step_is_never_lost(self):
        self.add("A")
        self.repo.add_account("B", "checking")
        self.assertIsNone(self.stack.undo())
        self.assertEqual(self.names(), ["A", "B"])

    def test_failed_step(self):
        self.add("A")
        with self.assertRaises(ValueError):
            self.add("A")
        self.assertEqual(self.stack.undo(), "Add A")

    def test_depth_is_limited(self):
        for n in range(UndoStack.LIMIT + 3):
            self.add(f"A{n:02}")
        while self.stack.undo():
            pass
        self.assertEqual(len(self.names()), 3)


if __name__ == "__main__":
    unittest.main()

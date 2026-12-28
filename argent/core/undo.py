"""Undo for the open file, by keeping a copy of it from before each change."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Optional


class UndoStack:
    LIMIT = 10

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self._copies: list[tuple[str, sqlite3.Connection]] = []
        self._changes = conn.total_changes

    @contextmanager
    def step(self, label: str):
        """Make whatever changes inside the block undoable as one step."""
        self._drop_if_stale()
        copy = sqlite3.connect(":memory:")
        self.conn.backup(copy)
        try:
            yield
        except BaseException:
            self.conn.rollback()  # a failed change leaves nothing half-done
            raise
        finally:
            if self.conn.total_changes == self._changes:
                copy.close()
            else:
                self._copies.append((label, copy))
                if len(self._copies) > self.LIMIT:
                    self._copies.pop(0)[1].close()
                self._changes = self.conn.total_changes

    def label(self) -> Optional[str]:
        """What undo() would undo, or None."""
        self._drop_if_stale()
        return self._copies[-1][0] if self._copies else None

    def undo(self) -> Optional[str]:
        label = self.label()
        if label is not None:
            copy = self._copies.pop()[1]
            self.conn.rollback()  # SQLite cannot restore into an open transaction
            copy.backup(self.conn)
            copy.close()
            self._changes = self.conn.total_changes
        return label

    def clear(self) -> None:
        for _, copy in self._copies:
            copy.close()
        self._copies.clear()
        self._changes = self.conn.total_changes

    def _drop_if_stale(self) -> None:
        # a change made outside step() would be lost along with the undone one
        if self.conn.total_changes != self._changes:
            self.clear()

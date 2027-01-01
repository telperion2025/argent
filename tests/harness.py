# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Shared fixtures: an in-memory-style temp .money database per test."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest

from moneyclone.core.db import connect


class ArgentTestCase(unittest.TestCase):
    """Base case: fresh database on disk (temp dir), cleaned up after."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self._tmp.name, "test.money")
        self.conn = connect(self.db_path)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    # helpers -----------------------------------------------------------

    def cat_id(self, name: str) -> int:
        row = self.conn.execute(
            "SELECT id FROM categories WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise AssertionError(f"no category {name!r}")
        return row["id"]

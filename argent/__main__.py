# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Argent — a personal finance manager modelled on Microsoft Money Plus Sunset.

Usage:
    python -m argent [file.money]
"""
from __future__ import annotations

import sys
from pathlib import Path

DEFAULT_FILE = "~/Documents/Argent/argent.money"


def main() -> None:
    db_path = Path(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_FILE).expanduser()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    from argent.ui.main_window import run
    run(str(db_path))


if __name__ == "__main__":
    main()

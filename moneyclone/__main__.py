"""Money clone V0.1 — checkbook register core.

Usage:
    python -m moneyclone [file.money]
"""
from __future__ import annotations

import sys
from pathlib import Path

DEFAULT_FILE = "~/Documents/MoneyClone/money.money"


def main() -> None:
    db_path = Path(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_FILE).expanduser()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    from moneyclone.ui.main_window import run
    run(str(db_path))


if __name__ == "__main__":
    main()

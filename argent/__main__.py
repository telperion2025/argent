"""Argent — a personal finance manager modelled on Microsoft Money Plus Sunset.

Usage:
    python -m argent [file.money]

Without a file, opens the one used last (at first ~/Documents/Argent/argent.money).
"""
from __future__ import annotations

import sys


def main() -> None:
    from argent.ui.session import run
    run(sys.argv[1] if len(sys.argv) > 1 else None)


if __name__ == "__main__":
    main()

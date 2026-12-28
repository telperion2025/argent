#!/bin/bash
# Usage: check_app.sh Argent.app output-folder
# Opens a money file with the built app the way Finder does, takes a
# screenshot, quits, and checks what the app left behind.
set -euo pipefail
app=$1
out=$2
mkdir -p "$out"
folder=$(mktemp -d)
data="$folder/Demo.money"

python - "$data" <<'PY'
import sys
from argent.core import files
from argent.core.repository import Repository
repo = Repository(files.open_file(sys.argv[1]))
acct = repo.add_account("Cheque", "checking", 1000000)
repo.add_account("Savings", "savings", 5000000)
food = repo.find_category_by_path("Food:Groceries")
for day in range(1, 9):
    repo.add_transaction(acct, f"2026-01-{day:02}", "Pick n Pay", -12345 * day, food)
PY

open -a "$PWD/$app" "$data"
sleep 15
pgrep -x Argent
screencapture -x "$out/main-window.png" || echo "no screenshot"
backups=("$folder/Argent Backups/Demo 20"*.money)
test -f "${backups[0]}"          # the automatic backup: the file was opened

# Qt answers the quit request with "cancelled" and then leaves by itself, so
# osascript reports an error even on success. What counts is that it exits.
osascript -e 'tell application "Argent" to quit' || true
for _ in $(seq 20); do pgrep -x Argent >/dev/null || break; sleep 1; done
if pgrep -x Argent; then echo "Argent did not quit"; exit 1; fi
test -f "$folder/Argent Backups/Demo last closed.money"
test "$(stat -f %Lp "$data")" = 600

log="$HOME/Library/Application Support/Argent/argent.log"
if [ -s "$log" ]; then cat "$log"; exit 1; fi
echo "The app opened, backed up and quit cleanly."

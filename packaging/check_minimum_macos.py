"""Usage: check_minimum_macos.py Argent.app

Fail if any program or library in the app was built for a newer macOS than
the app claims to need. macOS would refuse to load it on an older Mac, and no
build machine runs a macOS that old to find out by trying.
"""

import plistlib
import re
import subprocess
import sys
from pathlib import Path

MACH_O = {bytes.fromhex(m) for m in ("cffaedfe", "cafebabe", "cafebabf")}


def version(text: str) -> tuple[int, int]:
    major, _, rest = text.partition(".")
    return int(major), int(rest.partition(".")[0] or 0)


app = Path(sys.argv[1])
with open(app / "Contents" / "Info.plist", "rb") as f:
    claimed = version(plistlib.load(f)["LSMinimumSystemVersion"])

checked, unknown, too_new, highest = 0, [], [], (0, 0)
for path in sorted(app.rglob("*")):
    if path.is_symlink() or not path.is_file():
        continue
    with open(path, "rb") as f:
        if f.read(4) not in MACH_O:
            continue
    out = subprocess.run(["otool", "-arch", "all", "-l", str(path)],
                         capture_output=True, text=True, check=True).stdout
    found = re.findall(
        r"cmd LC_BUILD_VERSION\n(?:.*\n){2}\s*minos (\S+)"
        r"|cmd LC_VERSION_MIN_MACOSX\n.*\n\s*version (\S+)", out)
    checked += 1
    if not found:
        unknown.append(path.relative_to(app))
        continue
    needs = max(version(a or b) for a, b in found)
    highest = max(highest, needs)
    if needs > claimed:
        too_new.append((path.relative_to(app), needs))

print(f"{checked} programs and libraries checked. "
      f"The newest macOS any of them needs is {highest[0]}.{highest[1]}; "
      f"the app claims {claimed[0]}.{claimed[1]}.")
for path in unknown:
    print("no version found:", path)
for path, needs in too_new:
    print(f"needs {needs[0]}.{needs[1]}: {path}")
sys.exit(1 if too_new or unknown or checked < 20 else 0)

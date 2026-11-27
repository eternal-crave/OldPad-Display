# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Davit Khudaverdyan
"""Build dist/OldPad-Display-Mac.zip: everything a Mac user needs, nothing Windows-only.

The zip stores Unix permissions, so start-mac.command stays executable when
the Mac user unzips it with Finder.
"""

import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = "OldPad-Display-Mac"
FILES = [
    # (source, name in the kit, executable?)
    ("README-Mac.md", "README.md", False),
    ("LICENSE", "LICENSE", False),
    ("oldpad_display.py", "oldpad_display.py", False),
    ("web/index.html", "web/index.html", False),
    ("requirements.txt", "requirements.txt", False),
    ("start-mac.command", "start-mac.command", True),
]


def main():
    out = HERE / "dist" / (ROOT + ".zip")
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for src, name, executable in FILES:
            data = (HERE / src).read_bytes()
            if src.endswith((".command", ".py", ".txt", ".md", ".html")) or src == "LICENSE":
                data = data.replace(b"\r\n", b"\n")  # Mac line endings
            info = zipfile.ZipInfo("%s/%s" % (ROOT, name), date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3  # Unix, so the permissions below are honoured
            info.external_attr = ((0o100755 if executable else 0o100644) << 16)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    print(out)


if __name__ == "__main__":
    main()

# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Davit Khudaverdyan
"""Build the download kits in dist/:

    OldPad-Display-Windows.zip
    OldPad-Display-Mac.zip

Each holds only what that system needs, plus its own guide as README.md.
The names carry no version, so the "latest release" download links in
README.md keep working for every new release.

The zips store Unix permissions, so start-mac.command stays executable when
a Mac user unzips it with Finder.
"""

import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

KITS = {
    "OldPad-Display-Windows": {
        "newline": b"\r\n",  # Notepad and cmd.exe are happiest with CRLF
        "files": [
            # (source, name in the kit, executable?)
            ("README-Windows.md", "README.md", False),
            ("LICENSE", "LICENSE", False),
            ("oldpad_display.py", "oldpad_display.py", False),
            ("sudovda.py", "sudovda.py", False),
            ("firewall.py", "firewall.py", False),
            ("web/index.html", "web/index.html", False),
            ("requirements.txt", "requirements.txt", False),
            ("start-windows.bat", "start-windows.bat", False),
        ],
    },
    "OldPad-Display-Mac": {
        "newline": b"\n",
        "files": [
            ("README-Mac.md", "README.md", False),
            ("LICENSE", "LICENSE", False),
            ("oldpad_display.py", "oldpad_display.py", False),
            ("web/index.html", "web/index.html", False),
            ("requirements.txt", "requirements.txt", False),
            ("start-mac.command", "start-mac.command", True),
        ],
    },
}


def build(root, kit):
    out = HERE / "dist" / (root + ".zip")
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for src, name, executable in kit["files"]:
            data = (HERE / src).read_bytes().replace(b"\r\n", b"\n")
            if kit["newline"] != b"\n":
                data = data.replace(b"\n", kit["newline"])
            info = zipfile.ZipInfo("%s/%s" % (root, name), date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3  # Unix, so the permissions below are honoured
            info.external_attr = ((0o100755 if executable else 0o100644) << 16)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    return out


def main():
    for root, kit in KITS.items():
        print(build(root, kit))


if __name__ == "__main__":
    main()

# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Davit Khudaverdyan
"""Open Windows Firewall for OldPad Display only while it runs.

When someone cancels Windows' "allow access" prompt for Python, Windows saves
rules that block Python on private networks, and the iPad cannot connect.
OldPad Display never deletes or permanently changes those rules. Instead, a
small helper started with administrator rights (one Windows prompt per start)
does this:

  1. Turns those block rules off and adds a single allow rule: TCP on
     OldPad's port, from the local network only, on private networks only,
     for this Python program only.
  2. Waits until OldPad Display exits, however it exits (window closed,
     Ctrl+C, crash).
  3. Turns the block rules back on and deletes the allow rule.

Before changing anything it writes what it is about to change to
C:\\ProgramData\\OldPadDisplay\\firewall-state.json. If the helper itself is
killed (shutdown, log off), the next start restores everything first.

Run `python firewall.py --restore` (as administrator) to put things back by
hand.
"""

import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes as wt
from pathlib import Path

RULE_NAME = "OldPadDisplay-Temporary-Allow"
RULE_DISPLAY = "OldPad Display (temporary, removed when it closes)"
DATA_DIR = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "OldPadDisplay"
STATE_PATH = DATA_DIR / "firewall-state.json"
CREATE_NO_WINDOW = 0x08000000


def _q(text):
    """PowerShell single-quoted string literal."""
    return "'" + str(text).replace("'", "''") + "'"


def _ps(script):
    """Run PowerShell. Exit code 0 unless a command really failed: errors a
    script silences on purpose (-ErrorAction SilentlyContinue, for example
    removing a rule that is not there) must not count as failure, but with a
    bare -Command they would turn the exit code into 1."""
    wrapped = ("$ErrorActionPreference = 'Stop'; try { %s; exit 0 } "
               "catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }" % script)
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", wrapped],
        capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def process_image():
    """Full path of the running Python executable. In a venv this is the real
    interpreter (the one the firewall sees), not the venv's launcher."""
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = wt.HANDLE
    handle = k32.OpenProcess(0x1000, False, os.getpid())  # PROCESS_QUERY_LIMITED_INFORMATION
    try:
        buf = ctypes.create_unicode_buffer(32768)
        size = wt.DWORD(len(buf))
        if k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
    finally:
        k32.CloseHandle(handle)
    return sys.executable


_RULES_FOR_PROGRAM = (
    "$prog = %s; "
    "$rules = @(Get-NetFirewallApplicationFilter -ErrorAction SilentlyContinue | "
    "Where-Object { $_.Program -eq $prog } | Get-NetFirewallRule -ErrorAction SilentlyContinue | "
    "Where-Object { $_.Direction -eq 'Inbound' -and $_.Enabled -eq 'True' -and "
    "$_.Profile.ToString() -match 'Private|Any' -and $_.Name -ne %s }); "
)


def inspect(program, ip):
    """No admin needed. Counts enabled inbound rules for this program on
    private networks, and finds the category (Private/Public) of the network
    that `ip` belongs to."""
    script = (_RULES_FOR_PROGRAM % (_q(program), _q(RULE_NAME))) + (
        "$cat = ''; try { $cat = (Get-NetIPAddress -IPAddress %s -ErrorAction Stop | "
        "Get-NetConnectionProfile -ErrorAction Stop).NetworkCategory.ToString() } catch {}; "
        "@{ block = @($rules | Where-Object { $_.Action -eq 'Block' }).Count; "
        "allow = @($rules | Where-Object { $_.Action -eq 'Allow' }).Count; "
        "category = $cat } | ConvertTo-Json -Compress" % _q(ip or "0.0.0.0"))
    rc, out, err = _ps(script)
    if rc != 0 or not out:
        raise RuntimeError(err or "PowerShell returned nothing")
    return json.loads(out)


# --------------------------------------------------------------------------
# Elevated helper
# --------------------------------------------------------------------------

def _load_state():
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None


def restore():
    """Put back what a previous run changed. Only ever re-enables *block*
    rules and deletes OldPad's own allow rule, so it can never weaken the
    firewall, whatever the state file says."""
    state = _load_state() or {}
    names = [n for n in state.get("disabled", []) if isinstance(n, str)]
    script = (
        "foreach ($n in @(%s)) { $r = Get-NetFirewallRule -Name $n -ErrorAction SilentlyContinue; "
        "if ($r -and $r.Action -eq 'Block') { Set-NetFirewallRule -Name $n -Enabled True } }; "
        "Remove-NetFirewallRule -Name %s -ErrorAction SilentlyContinue"
        % (",".join(_q(n) for n in names) if names else "", _q(RULE_NAME)))
    rc, _, err = _ps(script)
    if rc != 0:
        raise RuntimeError("could not restore firewall rules: %s" % err)
    try:
        STATE_PATH.unlink()
    except FileNotFoundError:
        pass


def open_rules(program, port):
    rc, out, err = _ps((_RULES_FOR_PROGRAM % (_q(program), _q(RULE_NAME)))
                       + "@($rules | Where-Object { $_.Action -eq 'Block' } | "
                         "ForEach-Object { $_.Name }) | ConvertTo-Json -Compress")
    if rc != 0:
        raise RuntimeError(err)
    names = json.loads(out) if out else []
    if isinstance(names, str):
        names = [names]
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps({"disabled": names, "program": program, "port": port}, indent=2),
                          encoding="utf-8")
    script = (
        "foreach ($n in @(%s)) { Set-NetFirewallRule -Name $n -Enabled False }; "
        "New-NetFirewallRule -Name %s -DisplayName %s -Direction Inbound -Action Allow -Protocol TCP "
        "-LocalPort %d -Program %s -Profile Private -RemoteAddress LocalSubnet | Out-Null"
        % (",".join(_q(n) for n in names) if names else "", _q(RULE_NAME), _q(RULE_DISPLAY),
           int(port), _q(program)))
    rc, _, err = _ps(script)
    if rc != 0:
        raise RuntimeError(err)
    return len(names)


def wait_for_exit(pid):
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = wt.HANDLE
    handle = k32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return  # already gone
    try:
        k32.WaitForSingleObject(handle, 0xFFFFFFFF)
    finally:
        k32.CloseHandle(handle)


def helper(pid, program, port, result_path):
    def report(**result):
        try:
            Path(result_path).write_text(json.dumps(result), encoding="utf-8")
        except Exception:
            pass

    try:
        restore()  # anything a killed earlier run left behind
        disabled = open_rules(program, port)
    except Exception as exc:
        try:
            restore()
        except Exception:
            pass
        report(ok=False, error=str(exc)[:500])
        return 1
    report(ok=True, disabled=disabled)
    wait_for_exit(pid)
    for attempt in range(3):
        try:
            restore()
            break
        except Exception:
            time.sleep(2)
    try:
        Path(result_path).unlink()
    except Exception:
        pass
    return 0


# --------------------------------------------------------------------------
# Called by oldpad_display.py (not elevated)
# --------------------------------------------------------------------------

def open_while_running(port, ip, say):
    """Make sure the iPad can reach this process until it exits.
    `say` prints a line for the user. Returns a short status line."""
    program = process_image()
    try:
        info = inspect(program, ip)
    except Exception as exc:
        return "Could not check Windows Firewall (%s)." % exc
    notes = []
    if info.get("category") == "Public":
        notes.append("Your network is set to Public, so Windows keeps other devices out. "
                     "Switch it to Private in Settings > Network & internet.")
    if info.get("block", 0) == 0 and info.get("allow", 0) > 0 and not STATE_PATH.exists():
        return " ".join(["Windows Firewall already lets the iPad in."] + notes)

    result_path = Path(os.environ.get("TEMP", str(Path.home()))) / ("oldpad-firewall-%d.json" % os.getpid())
    try:
        result_path.unlink()
    except FileNotFoundError:
        pass
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pythonw if pythonw.exists() else Path(sys.executable))
    params = subprocess.list2cmdline([
        str(Path(__file__).resolve()), "--helper", "--pid", str(os.getpid()),
        "--program", program, "--port", str(port), "--result", str(result_path)])
    say("Windows will ask for permission: click Yes to let the iPad through the firewall")
    say("while OldPad Display runs (it is closed again when you close this window).")
    shell32 = ctypes.windll.shell32
    shell32.ShellExecuteW.restype = ctypes.c_void_p
    rc = shell32.ShellExecuteW(None, "runas", exe, params, str(Path(__file__).resolve().parent), 0)
    if (rc or 0) <= 32:
        return " ".join(["Firewall left unchanged (permission was not given), "
                         "so the iPad may not be able to connect."] + notes)
    deadline = time.time() + 180
    while time.time() < deadline:
        if result_path.exists():
            try:
                result = json.loads(result_path.read_text(encoding="utf-8"))
            except Exception:
                time.sleep(0.3)
                continue
            if result.get("ok"):
                return " ".join(["Firewall: port %d is open to your local network until this window closes."
                                 % port] + notes)
            return " ".join(["Could not open the firewall: %s" % result.get("error", "?")] + notes)
        time.sleep(0.3)
    return " ".join(["No answer from the firewall helper, so the iPad may not be able to connect."] + notes)


def main():
    p = argparse.ArgumentParser(description="OldPad Display firewall helper (Windows).")
    p.add_argument("--helper", action="store_true")
    p.add_argument("--restore", action="store_true", help="undo OldPad's firewall changes (run as administrator)")
    p.add_argument("--pid", type=int)
    p.add_argument("--program")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--result")
    args = p.parse_args()
    if args.restore:
        restore()
        print("Firewall rules restored.")
        return 0
    if args.helper and args.pid and args.program and args.result:
        return helper(args.pid, args.program, args.port, args.result)
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())

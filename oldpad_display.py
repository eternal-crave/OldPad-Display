#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Davit Khudaverdyan
"""
OldPad Display - use an old iPad (iOS 9 and newer) as a second monitor.

This is the computer side. It captures one screen (normally a virtual one,
see README.md), sends only the parts that changed as JPEG patches over a
WebSocket, and turns touches on the iPad back into mouse clicks, drags and
scrolling. The iPad side is a plain web page (web/index.html) that Safari
opens, so nothing has to be installed or sideloaded on the iPad.

Works on Windows 10/11 and macOS. Python 3.9 or newer.
"""

from __future__ import annotations

import argparse
import asyncio
import atexit
import concurrent.futures
import ctypes
import importlib
import io
import json
import random
import socket
import struct
import sys
import time
from pathlib import Path

if sys.platform == "win32":
    import ctypes.wintypes

    # Work in physical pixels so screen capture and mouse coordinates agree
    # on displays that use Windows scaling (125 %, 150 % ...).
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

import mss
import numpy as np
from aiohttp import WSMsgType, web
from PIL import Image, ImageDraw

try:
    from pynput.mouse import Button
    from pynput.mouse import Controller as MouseController
except Exception:  # touch input is optional; streaming still works
    Button = None
    MouseController = None
try:
    from pynput.keyboard import Controller as KeyboardController
    from pynput.keyboard import Key, KeyCode
except Exception:  # keyboard input is optional too
    KeyboardController = Key = KeyCode = None

VERSION = "1.3"  # keep in step with PAGE_VERSION in web/index.html
HERE = Path(__file__).resolve().parent
WEB_DIR = HERE / "web"
CONFIG_PATH = Path.home() / ".oldpad-display.json"

TILE = 32                  # change detection grid, in output pixels
REFINE_DELAY = 0.35        # seconds a blurry area must stay still before it is resent sharp
FULL_FRAME_FRACTION = 0.6  # above this share of changed tiles, send one full frame
MAX_RECTS = 24             # above this many patches, send their bounding box instead
MOTION_FRACTION = 0.08     # changes bigger than this count as motion (scrolling, video)

# (JPEG quality, chroma subsampling) for moving content and for content at rest.
# Subsampling: 0 = 4:4:4 (crisp coloured text), 1 = 4:2:2, 2 = 4:2:0 (smallest).
# half_above: while content moves and more than this share of the screen
# changed, send it at half resolution (a quarter of the pixels for the iPad
# to decode); it is resent sharp once it stops. None = never.
QUALITY = {
    "low": {"motion": (45, 2), "still": (72, 2), "half_above": 0.0},
    "balanced": {"motion": (60, 2), "still": (85, 0), "half_above": 0.2},
    "sharp": {"motion": (70, 1), "still": (93, 0), "half_above": None},
}

# Updates sent before the iPad confirms drawing them. 2 lets the computer
# capture and send the next update while the iPad is still decoding one.
MAX_IN_FLIGHT = 2

_MSS = getattr(mss, "MSS", None) or mss.mss
RESAMPLE = getattr(Image, "Resampling", Image).BILINEAR


def _disable_captureblt():
    """mss blits with CAPTUREBLT, which makes the Windows mouse pointer flicker
    on every capture. With desktop composition (Windows 8+) the flag is not
    needed, so turn it off in whichever mss module defines it."""
    for name in ("mss.windows.gdi", "mss.windows"):
        try:
            module = importlib.import_module(name)
        except Exception:
            continue
        if hasattr(module, "CAPTUREBLT"):
            module.CAPTUREBLT = 0


if sys.platform == "win32":
    _disable_captureblt()


def log(*parts):
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


# --------------------------------------------------------------------------
# Screens
# --------------------------------------------------------------------------

def describe_monitors(mons):
    """Monitor list for the console and the iPad menu (numbered from 1)."""
    out = []
    for i, m in enumerate(mons):
        primary = m.get("is_primary")
        if primary is None:
            primary = m["left"] == 0 and m["top"] == 0
        name = m.get("name") or "Screen %d" % (i + 1)
        key = m.get("unique_id") or "%s|%dx%d" % (name, m["width"], m["height"])
        out.append({
            "n": i + 1,
            "name": name,
            "w": m["width"],
            "h": m["height"],
            "main": bool(primary),
            "key": key,
        })
    return out


def is_ipad_shaped(w, h):
    ratio = float(w) / float(h)
    return abs(ratio - 4.0 / 3.0) < 0.02 or abs(ratio - 3.0 / 4.0) < 0.02


def pick_monitor(described, wanted_number=None, saved_key=None):
    """Index (0-based) of the screen to stream."""
    if not described:
        return 0
    if wanted_number:
        return max(0, min(wanted_number - 1, len(described) - 1))
    if saved_key:
        for i, d in enumerate(described):
            if d["key"] == saved_key:
                return i
    # A non-main screen shaped like an iPad is almost certainly the virtual one.
    for i, d in enumerate(described):
        if not d["main"] and is_ipad_shaped(d["w"], d["h"]):
            return i
    for i, d in enumerate(described):
        if d["main"]:
            return i
    return 0


def fit(src_w, src_h, box_w, box_h):
    """Largest size with the source's aspect ratio inside the box, never upscaled."""
    s = min(1.0, float(box_w) / src_w, float(box_h) / src_h)
    return max(1, int(round(src_w * s))), max(1, int(round(src_h * s)))


# --------------------------------------------------------------------------
# Change detection and encoding
# --------------------------------------------------------------------------

def tile_any(diff, tile):
    """Boolean per tile: did any pixel in it change?"""
    h, w = diff.shape
    rows = np.logical_or.reduceat(diff, np.arange(0, h, tile), axis=0)
    return np.logical_or.reduceat(rows, np.arange(0, w, tile), axis=1)


def mask_to_rects(mask):
    """Merge a tile mask into rectangles (x0, y0, x1, y1) in tile units.
    Runs of tiles in a row are joined, and identical runs in consecutive rows
    are stacked, so a changed window becomes a single rectangle."""
    rects = []
    open_runs = {}
    for y in range(mask.shape[0]):
        row = mask[y]
        runs = []
        if row.any():
            edges = np.flatnonzero(np.diff(np.concatenate(([0], row.astype(np.int8), [0]))))
            runs = [(int(a), int(b)) for a, b in zip(edges[0::2], edges[1::2])]
        next_runs = {}
        for run in runs:
            rect = open_runs.pop(run, None)
            if rect is None:
                rect = [run[0], y, run[1], y + 1]
            else:
                rect[3] = y + 1
            next_runs[run] = rect
        rects.extend(open_runs.values())
        open_runs = next_runs
    rects.extend(open_runs.values())
    return rects


def pack_update(width, height, parts):
    """Binary message: header, then per patch x, y, w, h, length and JPEG bytes."""
    chunks = [struct.pack("<BBHHH", 1, 0, width, height, len(parts))]
    for x, y, w, h, data in parts:
        chunks.append(struct.pack("<HHHHI", x, y, w, h, len(data)))
        chunks.append(data)
    return b"".join(chunks)


class Encoder:
    """Captures one screen and turns what changed into JPEG patches.

    Every method runs on the session's single worker thread (mss objects must
    stay on the thread that made them). `geometry` is read by the event loop
    to map cursor and touch positions; it is replaced, never mutated.
    """

    def __init__(self, max_size):
        self.sct = None
        self.mons = []
        self.index = 0
        self.view = (1024, 768)
        self.max_size = max_size
        self.quality = "balanced"
        self.allow_half = True  # pages from before 1.1 cannot scale half-size patches
        self.geometry = None  # (monitor dict, output width, output height)
        self.prev = None

    def open(self):
        """(Re)create the capturer so newly added screens show up."""
        self.close()
        self.sct = _MSS()
        self.mons = [dict(m) for m in self.sct.monitors[1:]]
        return describe_monitors(self.mons)

    def close(self):
        if self.sct is not None:
            try:
                self.sct.close()
            except Exception:
                pass
            self.sct = None

    def configure(self, index=None, view=None, quality=None):
        if index is not None:
            self.index = max(0, min(index, len(self.mons) - 1))
        if view is not None:
            self.view = view
        if quality in QUALITY:
            self.quality = quality
        self.prev = None  # next update is a full frame

    def _reset(self, ow, oh):
        ty = (oh + TILE - 1) // TILE
        tx = (ow + TILE - 1) // TILE
        self.blurry = np.zeros((ty, tx), dtype=bool)
        self.changed_at = np.zeros((ty, tx), dtype=np.float64)
        self.streak = 0

    def grab(self):
        mon = self.mons[self.index]
        shot = self.sct.grab(mon)
        sw, sh = shot.width, shot.height  # real pixels (2x on Retina Macs)
        box_w = min(self.view[0], self.max_size[0])
        box_h = min(self.view[1], self.max_size[1])
        ow, oh = fit(sw, sh, box_w, box_h)
        self.geometry = (mon, ow, oh)
        raw = shot.raw
        img = Image.frombuffer("RGB", (sw, sh), bytes(raw), "raw", "BGRX", 0, 1)
        if (ow, oh) == (sw, sh):
            key = np.frombuffer(raw, dtype=np.uint32).reshape(sh, sw)
        else:
            img = img.resize((ow, oh), RESAMPLE)
            key = np.asarray(img)
        return img, key

    def _rects(self, mask, ow, oh):
        if mask.sum() > FULL_FRAME_FRACTION * mask.size:
            return [(0, 0, ow, oh)]
        rects = mask_to_rects(mask)
        if len(rects) > MAX_RECTS:
            ys, xs = np.nonzero(mask)
            rects = [(int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)]
        out = []
        for x0, y0, x1, y1 in rects:
            px, py = x0 * TILE, y0 * TILE
            out.append((px, py, min(x1 * TILE, ow) - px, min(y1 * TILE, oh) - py))
        return out

    @staticmethod
    def _encode(img, rects, quality, subsampling, half=False):
        """JPEG per rectangle. With half=True the JPEG has half the width and
        height; the header still carries the full size and the iPad scales it."""
        parts = []
        for x, y, w, h in rects:
            patch = img if (x, y, w, h) == (0, 0) + img.size else img.crop((x, y, x + w, y + h))
            if half and w >= 4 and h >= 4:
                patch = patch.reduce(2)
            buf = io.BytesIO()
            patch.save(buf, "JPEG", quality=quality, subsampling=subsampling)
            parts.append((x, y, w, h, buf.getvalue()))
        return parts

    def next_update(self, now):
        """Capture once. Returns a packed update, or None when nothing changed."""
        img, key = self.grab()
        ow, oh = img.size
        first = self.prev is None or self.prev.shape != key.shape
        if first:
            self._reset(ow, oh)
            changed = np.ones(self.blurry.shape, dtype=bool)
        else:
            diff = key != self.prev
            if diff.ndim == 3:
                diff = diff.any(axis=2)
            changed = tile_any(diff, TILE)

        profile = QUALITY[self.quality]
        parts = []
        n_changed = int(changed.sum())
        if n_changed:
            self.streak += 1
            motion = not first and (
                n_changed > MOTION_FRACTION * changed.size or self.streak > 3)
            q, ss = profile["motion" if motion else "still"]
            half = (motion and self.allow_half and profile["half_above"] is not None
                    and n_changed > profile["half_above"] * changed.size)
            parts += self._encode(img, self._rects(changed, ow, oh), q, ss, half)
            if motion:
                self.blurry |= changed
            else:
                self.blurry &= ~changed
            self.changed_at[changed] = now
            self.prev = key.copy()
        else:
            self.streak = 0

        # Areas sent blurry during motion get resent sharp once they settle.
        settled = self.blurry & ~changed & ((now - self.changed_at) > REFINE_DELAY)
        if settled.any():
            q, ss = profile["still"]
            parts += self._encode(img, self._rects(settled, ow, oh), q, ss)
            self.blurry &= ~settled

        if not parts:
            return None
        return pack_update(ow, oh, parts)


# --------------------------------------------------------------------------
# Mouse
# --------------------------------------------------------------------------

class Mouse:
    def __init__(self, enabled):
        self.ctrl = None
        if enabled and MouseController is not None:
            try:
                self.ctrl = MouseController()
            except Exception as exc:
                log("Touch input disabled:", exc)
        self.held = False
        self.acc_x = 0.0
        self.acc_y = 0.0

    def position(self):
        if sys.platform == "win32":
            pt = ctypes.wintypes.POINT()
            if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
                return pt.x, pt.y
            return None
        if self.ctrl is None:
            return None
        try:
            return self.ctrl.position
        except Exception:
            return None

    def act(self, action, pos):
        c = self.ctrl
        if c is None:
            return
        c.position = pos
        if action == "down":
            c.press(Button.left)
            self.held = True
        elif action == "up":
            c.release(Button.left)
            self.held = False
        elif action == "click":
            c.click(Button.left)
        elif action == "rclick":
            c.click(Button.right)

    def scroll(self, pos, dx, dy):
        """dx, dy: finger travel in screen pixels. Content follows the finger."""
        c = self.ctrl
        if c is None:
            return
        c.position = pos
        self.acc_x += dx
        self.acc_y += dy
        if sys.platform == "win32":
            # 120 wheel units is one notch (about 3 lines); 40 px of travel per notch.
            ux, uy = int(self.acc_x * 3), int(self.acc_y * 3)
            self.acc_x -= ux / 3.0
            self.acc_y -= uy / 3.0
            user32 = ctypes.windll.user32
            if uy:
                user32.mouse_event(0x0800, 0, 0, ctypes.c_int32(uy).value & 0xFFFFFFFF, 0)
            if ux:
                user32.mouse_event(0x01000, 0, 0, ctypes.c_int32(-ux).value & 0xFFFFFFFF, 0)
        else:
            # pynput on macOS scrolls 10 pixels per unit.
            ux, uy = int(self.acc_x / 10), int(self.acc_y / 10)
            self.acc_x -= ux * 10
            self.acc_y -= uy * 10
            if ux or uy:
                c.scroll(ux, uy)

    def release(self):
        if self.held and self.ctrl is not None:
            try:
                self.ctrl.release(Button.left)
            except Exception:
                pass
        self.held = False


if sys.platform == "win32":
    from ctypes import wintypes

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    def _type_unicode(text):
        """Type text as Unicode characters: exact, whatever the keyboard layout or Caps Lock."""
        units = text.encode("utf-16-le")
        events = []
        for i in range(0, len(units), 2):
            unit = units[i] | (units[i + 1] << 8)
            for flags in (0x0004, 0x0004 | 0x0002):  # KEYEVENTF_UNICODE, then with KEYEVENTF_KEYUP
                events.append(_INPUT(type=1, u=_INPUTUNION(ki=_KEYBDINPUT(wVk=0, wScan=unit, dwFlags=flags))))
        arr = (_INPUT * len(events))(*events)
        ctypes.windll.user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT))


class Keyboard:
    """Types what the tablet's keyboard sends.

    Typed characters arrive as text and are typed exactly. Special keys and
    shortcuts arrive as one key plus the modifiers held with it; modifiers are
    pressed only around that key (or around a click), so none can be left
    stuck down on the computer.
    """

    NAMED = {
        "Enter": "enter", "Backspace": "backspace", "Tab": "tab", "Escape": "esc",
        "Delete": "delete", "Insert": "insert", "Home": "home", "End": "end",
        "PageUp": "page_up", "PageDown": "page_down", "ArrowLeft": "left",
        "ArrowRight": "right", "ArrowUp": "up", "ArrowDown": "down",
        "ContextMenu": "menu", " ": "space",
    }
    NAMED.update({"F%d" % i: "f%d" % i for i in range(1, 13)})
    MODS = {"ctrl": "ctrl", "alt": "alt", "shift": "shift", "meta": "cmd"}

    def __init__(self, enabled):
        self.ctrl = None
        if enabled and KeyboardController is not None:
            try:
                self.ctrl = KeyboardController()
            except Exception as exc:
                log("Keyboard input disabled:", exc)

    def press_mods(self, mods):
        """Press the named modifiers; returns what to pass to release_mods."""
        held = []
        if self.ctrl is None or not isinstance(mods, list):
            return held
        for name in mods:
            key = getattr(Key, self.MODS.get(name, ""), None)
            if key is not None and key not in held:
                self.ctrl.press(key)
                held.append(key)
        return held

    def release_mods(self, held):
        for key in reversed(held or []):
            try:
                self.ctrl.release(key)
            except Exception:
                pass

    def text(self, text):
        if self.ctrl is None or not text:
            return
        text = text[:64]
        if sys.platform == "win32":
            _type_unicode(text)
        else:
            try:
                self.ctrl.type(text)
            except Exception as exc:
                log("Could not type %s: %s" % (ascii(text), exc))

    def _resolve(self, name):
        if name in self.NAMED:
            return getattr(Key, self.NAMED[name], None)
        if len(name) == 1:
            if sys.platform == "win32" and (name.isdigit() or "a" <= name <= "z"):
                # Shortcut letters by virtual key, so Ctrl+C works on any layout.
                return KeyCode.from_vk(ord(name.upper()))
            return KeyCode.from_char(name)
        return None

    def key(self, name, mods):
        if self.ctrl is None:
            return
        key = self._resolve(name)
        if key is None:
            return
        held = self.press_mods(mods)
        try:
            self.ctrl.press(key)
            self.ctrl.release(key)
        except Exception as exc:
            log("Could not press %s: %s" % (ascii(name), exc))
        finally:
            self.release_mods(held)


# --------------------------------------------------------------------------
# Sessions
# --------------------------------------------------------------------------

class Session:
    """One connected iPad."""

    def __init__(self, srv, ws, peer, hello):
        self.srv = srv
        self.ws = ws
        self.peer = peer
        self.hello = hello
        self.enc = Encoder(srv.args.max_size)
        self.pool = concurrent.futures.ThreadPoolExecutor(1, thread_name_prefix="oldpad-capture")
        self.in_flight = 0             # updates sent but not yet drawn by the iPad
        self.slot = asyncio.Event()    # set whenever the iPad confirms one
        self.changes = {}
        self.input_on = bool(hello.get("input", True))
        self.held_mods = []            # modifiers held for a mouse drag (Shift+drag, Ctrl+drag)
        # Pages before 1.1 draw one update at a time and only at natural size.
        try:
            self.client_version = int(hello.get("v", 1))
        except (TypeError, ValueError):
            self.client_version = 1
        self.max_in_flight = MAX_IN_FLIGHT if self.client_version >= 2 else 1
        self.enc.allow_half = self.client_version >= 2
        self.mons = []

    async def call(self, fn, *args):
        return await asyncio.get_running_loop().run_in_executor(self.pool, fn, *args)

    @staticmethod
    def view_from(msg):
        try:
            w, h = int(msg.get("vw", 1024)), int(msg.get("vh", 768))
        except (TypeError, ValueError):
            w, h = 1024, 768
        return max(160, min(w, 4096)), max(120, min(h, 4096))

    async def send_json(self, obj):
        if not self.ws.closed:
            await self.ws.send_str(json.dumps(obj, separators=(",", ":")))

    async def send_hello(self):
        await self.send_json({
            "t": "hello",
            "ver": VERSION,
            "host": socket.gethostname(),
            "mons": [{k: d[k] for k in ("n", "name", "w", "h", "main")} for d in self.mons],
            "mon": self.enc.index + 1,
            "q": self.enc.quality,
            "input": self.srv.mouse.ctrl is not None,
        })

    async def stop(self, reason):
        log("Closing connection from %s (%s)" % (self.peer, reason))
        await self.ws.close()

    async def run(self):
        cfg = self.srv.config
        self.mons = await self.call(self.enc.open)
        index = pick_monitor(self.mons, self.srv.args.monitor, cfg.get("monitor"))
        quality = self.hello.get("q") if self.hello.get("q") in QUALITY else self.srv.args.quality
        await self.call(self.enc.configure, index, self.view_from(self.hello), quality)
        await self.send_hello()
        chosen = self.mons[self.enc.index] if self.mons else None
        if chosen:
            log("iPad connected from %s, showing screen %d (%dx%d%s)" % (
                self.peer, chosen["n"], chosen["w"], chosen["h"], ", main" if chosen["main"] else ""))

        tasks = [asyncio.ensure_future(self.stream_loop()), asyncio.ensure_future(self.side_loop())]
        try:
            async for msg in self.ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        await self.on_text(json.loads(msg.data))
                    except Exception as exc:
                        log("Bad message from iPad:", exc)
                elif msg.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                    break
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self.srv.mouse.release()
            self.srv.keyboard.release_mods(self.held_mods)
            self.held_mods = []
            self.pool.submit(self.enc.close)
            self.pool.shutdown(wait=False)
            log("iPad disconnected (%s)" % self.peer)

    async def on_text(self, m):
        t = m.get("t")
        if t == "ack":
            self.in_flight = max(0, self.in_flight - 1)
            self.slot.set()
        elif t == "m":
            self.mouse(m)
        elif t == "s":
            pos = self.to_screen(m.get("x", 0), m.get("y", 0))
            if pos and self.input_on:
                held = self.srv.keyboard.press_mods(m.get("m"))  # Ctrl+wheel zooms
                try:
                    self.srv.mouse.scroll(pos, float(m.get("dx", 0)), float(m.get("dy", 0)))
                finally:
                    self.srv.keyboard.release_mods(held)
        elif t == "k":
            if self.input_on:
                if m.get("a") == "text":
                    self.srv.keyboard.text(str(m.get("s", "")))
                elif m.get("a") == "key":
                    self.srv.keyboard.key(str(m.get("k", "")), m.get("m"))
        elif t == "view":
            self.changes["view"] = self.view_from(m)
        elif t == "mon":
            self.changes["refresh"] = True
            self.changes["number"] = int(m.get("n", 1))
        elif t == "q" and m.get("v") in QUALITY:
            self.changes["quality"] = m["v"]
            self.srv.config["quality"] = m["v"]
            self.srv.save_config()
        elif t == "input":
            self.input_on = bool(m.get("v"))
            if not self.input_on:
                self.srv.mouse.release()
                self.srv.keyboard.release_mods(self.held_mods)
                self.held_mods = []

    def to_screen(self, x, y):
        geo = self.enc.geometry
        if not geo:
            return None
        mon, ow, oh = geo
        try:
            fx, fy = float(x), float(y)
        except (TypeError, ValueError):
            return None
        sx = mon["left"] + fx * mon["width"] / ow
        sy = mon["top"] + fy * mon["height"] / oh
        sx = min(max(sx, mon["left"]), mon["left"] + mon["width"] - 1)
        sy = min(max(sy, mon["top"]), mon["top"] + mon["height"] - 1)
        return int(round(sx)), int(round(sy))

    def mouse(self, m):
        if not self.input_on:
            return
        action = m.get("a")
        if action not in ("move", "down", "up", "click", "rclick"):
            return
        pos = self.to_screen(m.get("x", 0), m.get("y", 0))
        if not pos:
            return
        kb = self.srv.keyboard
        if action == "down":
            # Shift+drag, Ctrl+drag: keep the modifiers down until the button goes up.
            kb.release_mods(self.held_mods)
            self.held_mods = kb.press_mods(m.get("m"))
            self.srv.mouse.act(action, pos)
        elif action == "up":
            self.srv.mouse.act(action, pos)
            kb.release_mods(self.held_mods)
            self.held_mods = []
        else:
            held = kb.press_mods(m.get("m")) if action != "move" else []
            try:
                self.srv.mouse.act(action, pos)
            finally:
                kb.release_mods(held)

    async def apply_changes(self):
        ch, self.changes = self.changes, {}
        index = None
        if ch.get("refresh"):
            self.mons = await self.call(self.enc.open)
        if "number" in ch:
            index = pick_monitor(self.mons, ch["number"])
            if self.mons:
                self.srv.config["monitor"] = self.mons[index]["key"]
                self.srv.save_config()
                d = self.mons[index]
                log("Switched to screen %d (%dx%d)" % (d["n"], d["w"], d["h"]))
        elif ch.get("refresh"):
            index = min(self.enc.index, max(0, len(self.mons) - 1))
        await self.call(self.enc.configure, index, ch.get("view"), ch.get("quality"))
        await self.send_hello()

    async def stream_loop(self):
        loop = asyncio.get_running_loop()
        interval = 1.0 / self.srv.args.fps
        failures = 0
        while not self.ws.closed:
            # Never more than MAX_IN_FLIGHT undrawn updates: the next capture
            # overlaps the iPad's decoding, but nothing piles up into lag.
            while self.in_flight >= self.max_in_flight and not self.ws.closed:
                self.slot.clear()
                try:
                    await asyncio.wait_for(self.slot.wait(), 5.0)
                except asyncio.TimeoutError:
                    self.in_flight = 0  # the iPad stopped answering; start counting afresh
            started = loop.time()
            if self.changes:
                await self.apply_changes()
            try:
                data = await self.call(self.enc.next_update, time.monotonic())
                failures = 0
            except Exception as exc:
                # Locked screen, UAC prompt, or a screen that was unplugged.
                failures += 1
                if failures in (1, 30):
                    log("Capture failed (%s), retrying..." % exc)
                await asyncio.sleep(1.0)
                self.changes["refresh"] = True
                continue
            if data:
                self.in_flight += 1
                await self.ws.send_bytes(data)
            delay = interval - (loop.time() - started)
            if delay > 0:
                await asyncio.sleep(delay)

    async def side_loop(self):
        """Mouse pointer position (drawn by the iPad) and a keep-alive."""
        loop = asyncio.get_running_loop()
        last = "init"
        last_sent = loop.time()
        while not self.ws.closed:
            await asyncio.sleep(1.0 / 30)
            cur = None
            geo = self.enc.geometry
            pos = self.srv.mouse.position()
            if geo and pos:
                mon, ow, oh = geo
                x = (pos[0] - mon["left"]) * ow / float(mon["width"])
                y = (pos[1] - mon["top"]) * oh / float(mon["height"])
                if 0 <= x < ow and 0 <= y < oh:
                    cur = (int(x), int(y))
            now = loop.time()
            if cur != last:
                await self.send_json({"t": "cur", "x": cur[0], "y": cur[1]} if cur else {"t": "cur", "h": 1})
                last = cur
                last_sent = now
            elif now - last_sent > 4:
                await self.send_json({"t": "p"})
                last_sent = now


# --------------------------------------------------------------------------
# Web server
# --------------------------------------------------------------------------

def make_icon(size=152):
    img = Image.new("RGB", (size, size), (22, 28, 38))
    d = ImageDraw.Draw(img)
    s = size / 152.0

    def box(x0, y0, x1, y1):
        return [int(x0 * s), int(y0 * s), int(x1 * s), int(y1 * s)]

    d.rectangle(box(44, 30, 128, 92), fill=(43, 179, 163))
    d.rectangle(box(24, 50, 108, 112), fill=(22, 28, 38))
    d.rectangle(box(24, 50, 108, 112), outline=(240, 244, 248), width=max(2, int(6 * s)))
    d.rectangle(box(58, 112, 74, 122), fill=(240, 244, 248))
    d.rectangle(box(44, 120, 88, 126), fill=(240, 244, 248))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


class Server:
    def __init__(self, args):
        self.args = args
        self.config = self.load_config()
        if args.pin:
            self.pin = args.pin
        elif args.no_pin:
            self.pin = ""
        else:
            self.pin = self.config.get("pin") or "%04d" % random.SystemRandom().randint(0, 9999)
            if self.config.get("pin") != self.pin:
                self.config["pin"] = self.pin
                self.save_config()
        if args.quality is None:
            args.quality = self.config.get("quality", "balanced")
        self.mouse = Mouse(enabled=not args.no_input)
        self.keyboard = Keyboard(enabled=not args.no_input)
        self.session = None
        self.icon = make_icon()

    @staticmethod
    def load_config():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def save_config(self):
        try:
            CONFIG_PATH.write_text(json.dumps(self.config, indent=2), encoding="utf-8")
        except Exception as exc:
            log("Could not save settings:", exc)

    async def index(self, request):
        html = (WEB_DIR / "index.html").read_bytes()
        return web.Response(body=html, content_type="text/html", charset="utf-8",
                            headers={"Cache-Control": "no-cache"})

    async def icon_png(self, request):
        return web.Response(body=self.icon, content_type="image/png")

    async def no_content(self, request):
        return web.Response(status=204)

    async def ws_handler(self, request):
        ws = web.WebSocketResponse(heartbeat=15.0, compress=False, max_msg_size=64 * 1024)
        await ws.prepare(request)
        peer = request.remote or "?"
        try:
            msg = await ws.receive(timeout=15)
            hello = json.loads(msg.data) if msg.type == WSMsgType.TEXT else {}
        except Exception:
            hello = {}
        if hello.get("t") != "hi":
            await ws.close()
            return ws
        if self.pin and str(hello.get("pin", "")) != self.pin:
            if hello.get("pin"):
                log("Wrong PIN from %s" % peer)
                await asyncio.sleep(1.0)  # slows down guessing
            else:
                log("Asking %s for the PIN" % peer)
            await ws.send_str(json.dumps({"t": "error", "e": "pin"}))
            await ws.close(code=4001, message=b"wrong pin")
            return ws

        old = self.session
        if old is not None:
            await old.stop("a new connection replaced it")
        session = Session(self, ws, peer, hello)
        self.session = session
        try:
            await session.run()
        finally:
            if self.session is session:
                self.session = None
        return ws

    def app(self):
        app = web.Application()
        app.router.add_get("/", self.index)
        app.router.add_get("/index.html", self.index)
        app.router.add_get("/icon.png", self.icon_png)
        app.router.add_get("/apple-touch-icon.png", self.icon_png)
        app.router.add_get("/apple-touch-icon-precomposed.png", self.icon_png)
        app.router.add_get("/favicon.ico", self.no_content)
        app.router.add_get("/ws", self.ws_handler)
        return app


def lan_addresses():
    found = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # no packet is sent; this only picks the LAN interface
        found.append(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in found:
                found.append(ip)
    except Exception:
        pass
    return [ip for ip in found if not ip.startswith("127.") and not ip.startswith("169.254.")]


def add_virtual_screen(size):
    """On Windows with the SudoVDA driver (it comes with the Apollo streaming
    app), add an iPad-sized screen for as long as OldPad Display runs.
    Returns the screen's size when one was added, otherwise None."""
    try:
        import sudovda
    except Exception:
        return None
    if not sudovda.installed():
        return None
    screen = sudovda.VirtualScreen()
    if not screen.open():
        log("Could not use the SudoVDA driver: %s" % screen.error)
        return None
    if screen.remove_leftover():
        # Our screen from a run that was killed; wait until Windows drops it.
        deadline = time.time() + 5
        while time.time() < deadline and is_ipad_shaped_extra_present():
            time.sleep(0.3)
    if is_ipad_shaped_extra_present():
        screen.remove()  # another iPad-shaped extra screen exists, so use that one
        return None
    with _MSS() as sct:
        count = len(sct.monitors) - 1
    if not screen.add(size[0], size[1]):
        log("Could not add a virtual screen: %s" % screen.error)
        screen.remove()
        return None
    atexit.register(screen.remove)        # Ctrl+C and normal exit
    _on_console_close(screen.remove)      # closing the window with X
    deadline = time.time() + 10
    while time.time() < deadline:
        time.sleep(0.5)
        with _MSS() as sct:
            if len(sct.monitors) - 1 > count:
                return size
    log("Windows has not shown the virtual screen yet; it may take a moment.")
    return size


def is_ipad_shaped_extra_present():
    with _MSS() as sct:
        described = describe_monitors(sct.monitors[1:])
    return any(not d["main"] and is_ipad_shaped(d["w"], d["h"]) for d in described)


_console_handlers = []  # keep the ctypes callbacks alive


def _on_console_close(callback):
    """Run callback when the console window is closed, the user logs off or
    Windows shuts down (atexit does not run in those cases)."""
    handler_type = ctypes.WINFUNCTYPE(ctypes.wintypes.BOOL, ctypes.wintypes.DWORD)

    def handler(event):
        if event in (2, 5, 6):  # CTRL_CLOSE_EVENT, CTRL_LOGOFF_EVENT, CTRL_SHUTDOWN_EVENT
            try:
                callback()
            except Exception:
                pass
        return False  # let Windows / Python carry on as usual

    fn = handler_type(handler)
    _console_handlers.append(fn)
    ctypes.windll.kernel32.SetConsoleCtrlHandler(fn, True)


def print_banner(srv, described, added=None, firewall_note=None):
    args = srv.args
    print()
    print("  OldPad Display %s" % VERSION)
    print("  ------------------")
    if added:
        print("  Added a %dx%d virtual screen for the iPad. It goes away when you" % added)
        print("  close this window. Move it in Settings > System > Display.")
        print()
    if firewall_note:
        print("  " + firewall_note)
        print()
    print("  Screens on this computer:")
    chosen = pick_monitor(described, args.monitor, srv.config.get("monitor"))
    for i, d in enumerate(described):
        mark = "->" if i == chosen else "  "
        print("   %s [%d] %dx%d  %s%s" % (mark, d["n"], d["w"], d["h"], d["name"],
                                       "  (main)" if d["main"] else ""))
    if described and described[chosen]["main"] and len(described) == 1:
        print()
        print("  Only one screen found, so the iPad will mirror it. To use the iPad")
        print("  as an extra screen, add a virtual display first (see README.md).")
    print()
    print("  On the iPad, open Safari and go to:")
    ips = lan_addresses() or ["<this computer's IP address>"]
    print("      http://%s:%d" % (ips[0], args.port))
    others = ["http://%s:%d" % (ip, args.port) for ip in ips[1:]]
    if sys.platform == "darwin":
        others.append("http://%s.local:%d" % (socket.gethostname().split(".")[0], args.port))
    if others:
        print("  If that does not open, try: %s" % ", ".join(others))
    if srv.pin:
        print()
        print("  PIN: %s" % srv.pin)
    print()
    print("  Tip: in Safari tap Share > Add to Home Screen for a full-screen app.")
    print("  Press Ctrl+C to stop.")
    print()


def parse_size(text):
    try:
        w, h = text.lower().split("x")
        return int(w), int(h)
    except Exception:
        raise argparse.ArgumentTypeError("use WIDTHxHEIGHT, for example 1024x768")


def main():
    p = argparse.ArgumentParser(description="Use an old iPad as a second monitor (open the shown address in Safari).")
    p.add_argument("--port", type=int, default=8765, help="web server port (default 8765)")
    p.add_argument("--host", default="0.0.0.0", help="address to listen on (default: all networks)")
    p.add_argument("--monitor", type=int, help="screen number to show (see --list); default: pick automatically")
    p.add_argument("--list", action="store_true", help="list screens and exit")
    p.add_argument("--fps", type=float, default=30.0, help="maximum frames per second (default 30)")
    p.add_argument("--quality", choices=sorted(QUALITY), help="picture quality (default balanced)")
    p.add_argument("--max-size", type=parse_size, default=(2048, 2048),
                   help="largest picture sent, WIDTHxHEIGHT (default 2048x2048)")
    p.add_argument("--virtual-screen", type=parse_size, default=(1024, 768), metavar="WxH",
                   help="size of the screen added on Windows when the SudoVDA driver is installed "
                        "(default 1024x768; 768x1024 for portrait)")
    p.add_argument("--no-virtual-screen", action="store_true",
                   help="don't add a virtual screen; show an existing screen instead")
    p.add_argument("--no-firewall", action="store_true",
                   help="Windows: don't open the firewall for the iPad while running")
    p.add_argument("--no-input", action="store_true", help="view only: ignore touch, mouse and keyboard")
    p.add_argument("--pin", help="use this PIN instead of the saved one")
    p.add_argument("--no-pin", action="store_true", help="do not ask for a PIN")
    args = p.parse_args()
    args.fps = max(1.0, min(args.fps, 60.0))

    added = None
    if not args.list:
        # Fail before touching any screens if OldPad is already running.
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            probe.bind((args.host, args.port))
        except OSError:
            print("Port %d is busy: OldPad Display is probably already running." % args.port)
            print("Close the other window, or start this one with --port 8766.")
            sys.exit(1)
        finally:
            probe.close()
    if sys.platform == "win32" and not args.list and not args.no_virtual_screen:
        added = add_virtual_screen(args.virtual_screen)

    firewall_note = None
    if (sys.platform == "win32" and not args.list and not args.no_firewall
            and args.host not in ("127.0.0.1", "localhost", "::1")):
        try:
            import firewall
            firewall_note = firewall.open_while_running(
                args.port, (lan_addresses() or [""])[0], lambda line: print("  " + line, flush=True))
        except Exception as exc:
            firewall_note = "Could not check Windows Firewall (%s)." % exc

    with _MSS() as sct:
        described = describe_monitors(sct.monitors[1:])
    if args.list:
        for d in described:
            print("[%d] %dx%d  %s%s" % (d["n"], d["w"], d["h"], d["name"], "  (main)" if d["main"] else ""))
        return

    srv = Server(args)
    print_banner(srv, described, added, firewall_note)
    try:
        web.run_app(srv.app(), host=args.host, port=args.port, print=None, access_log=None)
    except OSError as exc:
        print("Could not start the server on port %d: %s" % (args.port, exc))
        print("Another program may be using it. Try: --port 8766")
        sys.exit(1)


if __name__ == "__main__":
    main()

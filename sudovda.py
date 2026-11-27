# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Davit Khudaverdyan
"""Add a virtual screen through the SudoVDA driver (Windows only).

SudoVDA is a free virtual display driver that comes with the Apollo
game-streaming app (https://github.com/SudoMaker/SudoVDA). A program asks it
for a screen of a given size and keeps pinging it; the driver's watchdog
removes all its screens when nobody pings for a few seconds.

Do not rely on that watchdog for cleanup: Apollo's service pings the driver
all the time, so the watchdog never fires while Apollo is installed. OldPad
Display therefore removes its screen itself on exit, and removes a leftover
one (same fixed GUID) when it starts after a crash.

No administrator rights are needed: the driver accepts requests from normal
programs.
"""

import ctypes
import struct
import threading
import uuid
from ctypes import wintypes as wt

INTERFACE_GUID = "e5bcc234-1e0c-418a-a0d4-ef8b7501414d"
# Fixed, so Windows remembers where you placed the OldPad screen.
MONITOR_GUID = "0ad1d0c5-7a5e-4c1b-9b1e-01d9a0c0ffee"
DEVICE_NAME = b"OldPad"
SERIAL = b"OLDPAD-1"


def _ctl(function):
    # CTL_CODE(FILE_DEVICE_UNKNOWN, function, METHOD_BUFFERED, FILE_ANY_ACCESS)
    return (0x22 << 16) | (function << 2)


IOCTL_ADD = _ctl(0x800)
IOCTL_REMOVE = _ctl(0x801)
IOCTL_GET_WATCHDOG = _ctl(0x803)
IOCTL_PING = _ctl(0x888)
IOCTL_VERSION = _ctl(0x8FF)

_setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class _InterfaceData(ctypes.Structure):  # SP_DEVICE_INTERFACE_DATA
    _fields_ = [("cbSize", wt.DWORD), ("InterfaceClassGuid", _GUID), ("Flags", wt.DWORD),
                ("Reserved", ctypes.c_size_t)]


_setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
_setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(_GUID), wt.LPCWSTR, wt.HWND, wt.DWORD]
_setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_GUID), wt.DWORD, ctypes.POINTER(_InterfaceData)]
_setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(_InterfaceData), ctypes.c_void_p, wt.DWORD,
    ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
_setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
_kernel32.CreateFileW.restype = wt.HANDLE
_kernel32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD,
                                  wt.DWORD, wt.HANDLE]
_kernel32.DeviceIoControl.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, wt.DWORD,
                                      ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD),
                                      ctypes.c_void_p]
_kernel32.CloseHandle.argtypes = [wt.HANDLE]

_INVALID_HANDLE = wt.HANDLE(-1).value


def _device_path():
    """Path of the SudoVDA control device, or None when the driver is not installed."""
    guid = _GUID.from_buffer_copy(uuid.UUID(INTERFACE_GUID).bytes_le)
    devs = _setupapi.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, 0x2 | 0x10)  # PRESENT | DEVICEINTERFACE
    if not devs or devs == _INVALID_HANDLE:
        return None
    try:
        data = _InterfaceData(cbSize=ctypes.sizeof(_InterfaceData))
        if not _setupapi.SetupDiEnumDeviceInterfaces(devs, None, ctypes.byref(guid), 0, ctypes.byref(data)):
            return None
        need = wt.DWORD(0)
        _setupapi.SetupDiGetDeviceInterfaceDetailW(devs, ctypes.byref(data), None, 0, ctypes.byref(need), None)
        if not need.value:
            return None
        buf = ctypes.create_string_buffer(need.value)
        # SP_DEVICE_INTERFACE_DETAIL_DATA_W.cbSize: 8 on 64-bit Python, 6 on 32-bit.
        ctypes.cast(buf, ctypes.POINTER(wt.DWORD))[0] = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
        if not _setupapi.SetupDiGetDeviceInterfaceDetailW(devs, ctypes.byref(data), buf, need, None, None):
            return None
        return ctypes.wstring_at(ctypes.addressof(buf) + 4)
    finally:
        _setupapi.SetupDiDestroyDeviceInfoList(devs)


def installed():
    return _device_path() is not None


class VirtualScreen:
    def __init__(self):
        self.handle = None
        self.added = False
        self.error = ""
        self._stop = threading.Event()
        self._thread = None
        self._guid = uuid.UUID(MONITOR_GUID).bytes_le

    def _ioctl(self, code, data=b"", out_size=0):
        out = ctypes.create_string_buffer(max(out_size, 1))
        inbuf = ctypes.create_string_buffer(data, len(data)) if data else None
        got = wt.DWORD(0)
        ok = _kernel32.DeviceIoControl(self.handle, code, inbuf, len(data), out if out_size else None,
                                       out_size, ctypes.byref(got), None)
        return bool(ok), out.raw[:got.value]

    def open(self):
        path = _device_path()
        if path is None:
            self.error = "the SudoVDA driver is not installed"
            return False
        # GENERIC_READ | GENERIC_WRITE, share read/write, OPEN_EXISTING
        handle = _kernel32.CreateFileW(path, 0xC0000000, 0x3, None, 3, 0x80, None)
        if not handle or handle == _INVALID_HANDLE:
            self.error = "could not open the SudoVDA driver (error %d)" % ctypes.get_last_error()
            return False
        self.handle = handle
        return True

    def remove_leftover(self):
        """Remove an OldPad screen left behind by a run that was killed.
        Returns True if there was one."""
        if self.handle is None and not self.open():
            return False
        ok, _ = self._ioctl(IOCTL_REMOVE, self._guid)
        return ok

    def add(self, width, height, refresh=60):
        """Ask the driver for a screen. Returns True when it was added."""
        if self.handle is None and not self.open():
            return False
        self._ioctl(IOCTL_REMOVE, self._guid)  # never two OldPad screens
        params = (struct.pack("<III", width, height, refresh) + self._guid
                  + DEVICE_NAME.ljust(14, b"\0")[:13] + b"\0"
                  + SERIAL.ljust(14, b"\0")[:13] + b"\0")
        ok, _ = self._ioctl(IOCTL_ADD, params, 12)
        if not ok:
            self.error = "the driver refused to add a screen (error %d)" % ctypes.get_last_error()
            return False
        self.added = True
        self._stop.clear()
        self._thread = threading.Thread(target=self._keep_alive, name="sudovda-ping", daemon=True)
        self._thread.start()
        return True

    def _keep_alive(self):
        while not self._stop.wait(1.0):
            self._ioctl(IOCTL_PING)

    def remove(self):
        """Take the screen away again (also happens by itself if this process dies)."""
        self._stop.set()
        if self.handle is None:
            return
        if self.added:
            self._ioctl(IOCTL_REMOVE, self._guid)
            self.added = False
        _kernel32.CloseHandle(self.handle)
        self.handle = None

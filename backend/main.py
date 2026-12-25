"""Watches the state of the lock keys (Caps Lock, Num Lock, Scroll Lock).

It only *reads* the current state; it never reads key presses and never touches
the keyboard:

- Linux: the keyboard LEDs in /sys/class/leds (readable by every user). The
  desktop (X11 or Wayland) switches them whenever a lock key changes state.
- Windows: the toggle bit of GetKeyState.

poll() is called regularly and reports the keys whose state changed.
"""
import ctypes
import os
import platform
import time

# name: LED / setting name, code: Windows virtual-key code, ui: code used by the UI.
LOCK_KEYS = (
    {"name": "capslock",   "code": 0x14, "ui": "CL"},
    {"name": "numlock",    "code": 0x90, "ui": "NL"},
    {"name": "scrolllock", "code": 0x91, "ui": "SL"},
)
LEDS_DIR = "/sys/class/leds"
# How often the list of keyboard LEDs is re-scanned (keyboards plugged in or removed).
LED_RESCAN_SECONDS = 2.0


def majority(values):
    """True if at least half of the values are on; None if there are none."""
    values = list(values)
    return sum(values) * 2 >= len(values) if values else None


class LedFiles:
    """The brightness files of the keyboard LEDs (one per lock key and keyboard, e.g.
    input3::capslock), kept open: poll() runs 20 times a second, and re-reading an open sysfs
    file from the start (pread at offset 0) gives the current value without opening it again."""

    def __init__(self):
        self._entries = None   # LEDS_DIR listing at the last scan
        self._scanned_at = None
        self._paths = {}       # lock key name -> [brightness file]
        self._fds = {}         # brightness file -> open file descriptor

    def _rescan(self):
        self._scanned_at = time.monotonic()
        try:
            entries = sorted(os.listdir(LEDS_DIR))
        except OSError:
            entries = []
        if entries == self._entries:
            return
        self._entries = entries
        self._paths = {key["name"]: [f"{LEDS_DIR}/{entry}/brightness" for entry in entries
                                     if entry.endswith("::" + key["name"])] for key in LOCK_KEYS}
        wanted = {path for paths in self._paths.values() for path in paths}
        for path in list(self._fds):
            if path not in wanted:
                self._close(path)

    def _close(self, path):
        try:
            os.close(self._fds.pop(path))
        except (KeyError, OSError):
            pass

    def read(self, name):
        """{brightness file: on?} for every keyboard LED of this lock key."""
        if self._scanned_at is None or time.monotonic() - self._scanned_at > LED_RESCAN_SECONDS:
            self._rescan()
        leds = {}
        for path in self._paths.get(name, ()):
            try:
                fd = self._fds.get(path)
                if fd is None:
                    fd = self._fds[path] = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
                leds[path] = os.pread(fd, 16, 0).strip() not in (b"", b"0")
            except OSError:
                self._close(path)   # e.g. the keyboard was unplugged; opened again if it is back
        return leds


class LockStateWatcher:
    def __init__(self):
        self.os_name = platform.system()
        self._user32 = ctypes.WinDLL("User32.dll") if self.os_name == "Windows" else None
        self._leds = LedFiles() if self.os_name == "Linux" else None
        self._sources = {key["name"]: self._read(key) for key in LOCK_KEYS}
        # Current state of each key (None if it cannot be read on this system).
        self.states = {name: majority(sources.values()) for name, sources in self._sources.items()}

    def _read(self, key):
        """{source: on?}: one entry per keyboard LED on Linux, the toggle bit on Windows."""
        if self._leds is not None:
            return self._leds.read(key["name"])
        if self.os_name == "Windows":
            # Low bit of GetKeyState = toggle state (the return value is a signed SHORT).
            return {"GetKeyState": bool(self._user32.GetKeyState(key["code"]) & 1)}
        return {}

    def poll(self):
        """[(ui code, new state)] for every lock key whose state changed since the last poll."""
        changes = []
        for key in LOCK_KEYS:
            name = key["name"]
            before, now = self._sources[name], self._read(key)
            self._sources[name] = now
            # Only sources that changed count: a keyboard whose LED is not driven (or that
            # was just plugged in and is being synced) cannot outvote the ones that switched.
            changed = [on for source, on in now.items() if source in before and before[source] != on]
            if not changed:
                continue
            state = majority(changed)
            if state != self.states[name]:
                self.states[name] = state
                changes.append((key["ui"], state))
        return changes

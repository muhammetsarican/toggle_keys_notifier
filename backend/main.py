"""Watches the state of the lock keys (Caps Lock, Num Lock, Scroll Lock).

It only *reads* the current state; it never reads key presses and never touches
the keyboard:

- Linux: the keyboard LEDs in /sys/class/leds (readable by every user). The
  desktop (X11 or Wayland) switches them whenever a lock key changes state.
- Windows: the toggle bit of GetKeyState.

poll() is called regularly and reports the keys whose state changed.
"""
import ctypes
import glob
import platform
import time

# name: LED / setting name, code: Windows virtual-key code, ui: code used by the UI.
LOCK_KEYS = (
    {"name": "capslock",   "code": 0x14, "ui": "CL"},
    {"name": "numlock",    "code": 0x90, "ui": "NL"},
    {"name": "scrolllock", "code": 0x91, "ui": "SL"},
)
# How often the list of keyboard LEDs is re-scanned (keyboards plugged in or removed).
LED_RESCAN_SECONDS = 2.0


def majority(values):
    """True if at least half of the values are on; None if there are none."""
    values = list(values)
    return sum(values) * 2 >= len(values) if values else None


def led_paths(name):
    return glob.glob(f"/sys/class/leds/*::{name}/brightness")


def read_leds(name, paths=None):
    """{led path: on?} for every keyboard LED of this lock key (one per keyboard)."""
    leds = {}
    for path in led_paths(name) if paths is None else paths:
        try:
            with open(path) as f:
                leds[path] = f.read().strip() not in ("", "0")
        except OSError:
            continue
    return leds


class LockStateWatcher:
    def __init__(self):
        self.os_name = platform.system()
        self._user32 = ctypes.WinDLL("User32.dll") if self.os_name == "Windows" else None
        self._paths = {}
        self._scanned_at = None
        self._sources = {key["name"]: self._read(key) for key in LOCK_KEYS}
        # Current state of each key (None if it cannot be read on this system).
        self.states = {name: majority(sources.values()) for name, sources in self._sources.items()}

    def _read(self, key):
        """{source: on?}: one entry per keyboard LED on Linux, the toggle bit on Windows."""
        if self.os_name == "Linux":
            if self._scanned_at is None or time.monotonic() - self._scanned_at > LED_RESCAN_SECONDS:
                self._paths = {k["name"]: led_paths(k["name"]) for k in LOCK_KEYS}
                self._scanned_at = time.monotonic()
            return read_leds(key["name"], self._paths.get(key["name"]))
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

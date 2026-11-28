"""Find the "active" screen: the one the user is working on.

- KDE Plasma (Wayland and X11): KWin's own answer (org.kde.KWin.activeOutputName). By default
  KWin's active screen follows the mouse; with "Active screen follows mouse" turned off it is
  the screen of the focused window.
- Other X11 desktops: the screen under the mouse pointer.
- Other Wayland desktops (e.g. GNOME): Wayland does not let apps see the pointer or the focused
  window, so the active screen cannot be detected (detect() returns None).
- Windows: the screen under the mouse pointer.

The notifier runs as the desktop user. (Notifiers from before 1.5.0 ran as root; then the
D-Bus query is run as the desktop user, $SUDO_UID.)
"""
import glob
import os
import platform
import re
import shutil
import subprocess
import time

QUERY_TIMEOUT = 1.0
# Do not keep retrying KWin for every key press on desktops where it is not available.
UNAVAILABLE_RETRY_SECONDS = 60

_KWIN_QUERIES = (
    (["busctl", "--user", "call", "org.kde.KWin", "/KWin", "org.kde.KWin", "activeOutputName"], r'"(.*)"'),
    (["gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", "/KWin",
      "--method", "org.kde.KWin.activeOutputName"], r"'(.*)'"),
    (["qdbus6", "org.kde.KWin", "/KWin", "org.kde.KWin.activeOutputName"], r"^(\S+)$"),
)
_kwin_unavailable_until = 0.0

METHOD_KWIN = "KDE (KWin)"
METHOD_POINTER = "mouse pointer"


def _desktop_user():
    """(uid, gid) of the desktop user, also when running as root through sudo."""
    if os.geteuid() == 0 and os.environ.get("SUDO_UID", "").isdigit():
        return int(os.environ["SUDO_UID"]), int(os.environ.get("SUDO_GID", os.environ["SUDO_UID"]))
    return os.getuid(), os.getgid()


def _run_as_desktop_user(cmd):
    uid, gid = _desktop_user()
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "XDG_RUNTIME_DIR": f"/run/user/{uid}",
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus",
    }
    extra = {}
    if os.geteuid() == 0 and uid != 0:
        extra = dict(user=uid, group=gid, extra_groups=[])
    return subprocess.run(cmd, capture_output=True, text=True, timeout=QUERY_TIMEOUT, env=env,
                          stdin=subprocess.DEVNULL, **extra)


def kwin_active_output():
    """Name of KWin's active output (e.g. "DP-2"), or None if KWin is not available."""
    global _kwin_unavailable_until
    if time.monotonic() < _kwin_unavailable_until:
        return None
    for cmd, pattern in _KWIN_QUERIES:
        if shutil.which(cmd[0]) is None:
            continue
        try:
            result = _run_as_desktop_user(cmd)
        except (OSError, subprocess.SubprocessError):
            continue
        match = re.search(pattern, result.stdout.strip(), re.MULTILINE) if result.returncode == 0 else None
        if match and match.group(1):
            return match.group(1)
    _kwin_unavailable_until = time.monotonic() + UNAVAILABLE_RETRY_SECONDS
    return None


def is_wayland_session():
    """True if the desktop user runs a Wayland compositor (works without the user's env too)."""
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return True
    uid, _gid = _desktop_user()
    return bool(glob.glob(f"/run/user/{uid}/wayland-[0-9]*"))


def _monitor_at(monitors, x, y):
    for m in monitors:
        if m.x <= x < m.x + m.width and m.y <= y < m.y + m.height:
            return m
    return None


def _pointer_monitor(monitors, widget):
    try:
        x, y = widget.winfo_pointerxy()
    except Exception:
        return None
    return _monitor_at(monitors, x, y)


def detect(monitors, widget=None):
    """(monitor name, method) of the active screen, or (None, None) if it cannot be detected.

    widget: any Tk widget, used to read the mouse pointer position.
    """
    if platform.system() == "Linux":
        name = kwin_active_output()
        if name and any(m.name == name for m in monitors):
            return name, METHOD_KWIN
        # On Wayland the X pointer position is only updated over X11 windows, so it is not reliable.
        if widget is None or is_wayland_session():
            return None, None
    elif widget is None:
        return None, None
    monitor = _pointer_monitor(monitors, widget)
    return (monitor.name, METHOD_POINTER) if monitor is not None else (None, None)

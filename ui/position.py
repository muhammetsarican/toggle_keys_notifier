"""Popup placement shared by the notifier and the settings window.

The position is stored relative to the *centre* of the chosen monitor:
(0, 0) is the exact centre, x grows to the right and y grows downwards.
"Lock X" / "Lock Y" pin that axis to the centre (0).
The popup can be shown on several monitors at once, or only on the active screen
(see ui/active_screen.py); the same offset is used on each.
"""
from screeninfo import get_monitors

POPUP_WIDTH = 150
POPUP_HEIGHT = 125
# Default placement (bottom centre): popup top edge 175 px above the bottom of the screen.
DEFAULT_BOTTOM_MARGIN = 175


def list_monitors():
    try:
        return list(get_monitors())
    except Exception:
        return []


def primary_monitor(monitors):
    return next((m for m in monitors if getattr(m, "is_primary", False)), monitors[0] if monitors else None)


def find_monitor(monitors, name):
    """The monitor with this name, or the primary one ("" or not connected)."""
    if name:
        for m in monitors:
            if m.name == name:
                return m
    return primary_monitor(monitors)


def selected_names(settings):
    """Monitor names chosen in the settings ("" = primary monitor)."""
    return list(settings.get("monitors") or [""])


def find_monitors(monitors, names):
    """Connected monitors for these names, without duplicates, in order. Names of monitors that
    are not connected are skipped; if none is connected, the primary monitor is used."""
    found = []
    for name in names:
        if name:
            monitor = next((m for m in monitors if m.name == name), None)
        else:
            monitor = primary_monitor(monitors)
        if monitor is not None and all(monitor is not f for f in found):
            found.append(monitor)
    if not found and monitors:
        found.append(primary_monitor(monitors))
    return found


def display_name(m):
    """Readable monitor name: Windows reports names like \\\\.\\DISPLAY1."""
    name = m.name or "Screen"
    return name[4:] if name.startswith("\\\\.\\") else name


def monitor_label(m):
    return f"{display_name(m)}  {m.width}×{m.height}" + ("  (primary)" if getattr(m, "is_primary", False) else "")


def default_offset(monitor, popup_size=(POPUP_WIDTH, POPUP_HEIGHT)):
    """Offset of the original bottom-centre placement."""
    popup_h = popup_size[1]
    return 0, int(round(monitor.height / 2 - DEFAULT_BOTTOM_MARGIN + popup_h / 2))


def clamp_offset(monitor, x, y, popup_size=(POPUP_WIDTH, POPUP_HEIGHT)):
    """Keep the whole popup on the monitor."""
    max_x = max(0, (monitor.width - popup_size[0]) // 2)
    max_y = max(0, (monitor.height - popup_size[1]) // 2)
    return max(-max_x, min(max_x, int(x))), max(-max_y, min(max_y, int(y)))


def resolve_offset(settings, monitor, popup_size=(POPUP_WIDTH, POPUP_HEIGHT)):
    """Offset from the monitor centre to use for these settings (locks and bounds applied)."""
    if settings.get("custom_position"):
        x, y = settings.get("position_x", 0), settings.get("position_y", 0)
    else:
        x, y = default_offset(monitor, popup_size)
    if settings.get("lock_x"):
        x = 0
    if settings.get("lock_y"):
        y = 0
    return clamp_offset(monitor, x, y, popup_size)


def offset_to_screen(monitor, x, y, popup_size=(POPUP_WIDTH, POPUP_HEIGHT)):
    """Top-left screen coordinates of the popup for an offset from the monitor centre."""
    left = monitor.x + monitor.width / 2 + x - popup_size[0] / 2
    top = monitor.y + monitor.height / 2 + y - popup_size[1] / 2
    return int(round(left)), int(round(top))


def target_names(settings, active_name=None):
    """Monitor names to show the popup on. In "active" mode that is the active screen, or the
    primary monitor when the active screen could not be detected."""
    if settings.get("screen_mode") == "active":
        return [active_name] if active_name else [""]
    return selected_names(settings)


def popup_origins(settings, monitors=None, popup_size=(POPUP_WIDTH, POPUP_HEIGHT), active_name=None):
    """Top-left screen coordinates of the popup on every target monitor ([] if none detected)."""
    monitors = list_monitors() if monitors is None else monitors
    origins = []
    for monitor in find_monitors(monitors, target_names(settings, active_name)):
        x, y = resolve_offset(settings, monitor, popup_size)
        origins.append(offset_to_screen(monitor, x, y, popup_size))
    return origins

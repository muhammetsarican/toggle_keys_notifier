"""Rounded corners for the app's borderless windows (popups, translation box, Translate button).

Tk windows are always rectangles; CustomTkinter only rounds the widgets inside them. The
window itself is clipped here:
- Linux X11 sessions: the X SHAPE extension, through python-xlib (installed with pystray).
- Windows: SetWindowRgn with a rounded-rectangle region.
- Linux Wayland sessions: not done. The popups are X windows there (XWayland), and the
  compositor (tested: KDE Plasma 6) draws them as full rectangles, so the cut-off corners
  would appear black instead of transparent. Tk cannot draw transparent pixels either.
Elsewhere, or when it fails, the window simply keeps square corners.

The shape must be set before the window is shown: compositors read it when the window
appears. round_corners() therefore briefly re-shows a window that was already visible when
its shape was first set or changed.

Call round_corners(window) after the window is shown and whenever its size changes; it does
nothing when the size has not changed since the last call.
"""
import math
import os
import platform

import app_config

RADIUS = 10          # in pixels at 100 % scaling

_display = None
_failed = False


def _x_display():
    global _display
    if _display is None:
        from Xlib import display
        _display = display.Display()
        if not _display.has_extension("SHAPE"):
            raise RuntimeError("the X server has no SHAPE extension")
    return _display


def rounded_rectangles(width, height, radius):
    """Rows of a rounded rectangle as (x, y, width, height) rectangles (no anti-aliasing)."""
    radius = max(0, min(radius, width // 2, height // 2))
    rects = []
    for row in range(radius):
        # horizontal inset of this row of the corner arc (pixel centres)
        dy = radius - row - 0.5
        inset = int(math.ceil(radius - math.sqrt(max(0.0, radius * radius - dy * dy))))
        rects.append((inset, row, width - 2 * inset, 1))
        rects.append((inset, height - 1 - row, width - 2 * inset, 1))
    rects.append((0, radius, width, height - 2 * radius))
    return [r for r in rects if r[2] > 0 and r[3] > 0]


def _apply_x11(window, width, height, radius):
    from Xlib import X
    from Xlib.ext import shape
    d = _x_display()
    xid = int(window.wm_frame(), 16)   # the toplevel X window (not Tk's inner one)
    target = d.create_resource_object("window", xid)
    target.shape_rectangles(shape.SO.Set, shape.SK.Bounding, X.Unsorted, 0, 0,
                            rounded_rectangles(width, height, radius))
    d.flush()


def _apply_windows(window, width, height, radius):
    import ctypes
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
    region = gdi32.CreateRoundRectRgn(0, 0, width + 1, height + 1, 2 * radius, 2 * radius)
    user32.SetWindowRgn(hwnd, region, True)  # the window owns the region from now on


def is_supported():
    system = platform.system()
    if system == "Windows":
        return True
    return system == "Linux" and not os.environ.get("WAYLAND_DISPLAY")


def round_corners(window, radius=RADIUS):
    global _failed
    if _failed or not is_supported():
        return
    try:
        window.update_idletasks()
        width, height = window.winfo_width(), window.winfo_height()
        if width <= 1 or height <= 1:
            return  # not shown yet
        scaling = window._get_window_scaling() if hasattr(window, "_get_window_scaling") else 1.0
        pixels = max(1, round(radius * scaling))
        if getattr(window, "_tkn_rounded", None) == (width, height, pixels):
            return
        system = platform.system()
        if system == "Linux":
            _apply_x11(window, width, height, pixels)
            # Re-show it, so the window manager / compositor picks up the new shape.
            window.withdraw()
            window.deiconify()
        elif system == "Windows":
            _apply_windows(window, width, height, pixels)
        else:
            return
        window._tkn_rounded = (width, height, pixels)
    except Exception as e:
        _failed = True  # keep square corners; don't retry for every popup
        app_config.log("rounded corners not available:", e)

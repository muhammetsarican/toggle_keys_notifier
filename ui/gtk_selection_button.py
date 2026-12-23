"""The Translate button drawn with GTK, for real rounded corners on Linux.

Tk windows cannot be transparent, so on Wayland (KDE Plasma) their corners cannot be rounded.
A GTK window can: it gets a visual with an alpha channel, so the corners outside the rounded
button are transparent. It runs through XWayland (GDK_BACKEND=x11) because Wayland does not let
a window choose its own position.

Run as a separate process by ui/selection_button.py (GTK and Tk each need their own main loop).
Commands arrive on stdin as JSON lines:
  {"cmd": "show", "x": 100, "y": 200,                 # top-left wish (clamped to "bounds")
   "bounds": [x, y, width, height] or null,           # the monitor to stay on
   "centre": false,                                   # true: x, y is the button's bottom centre
   "text": "Translate · 40/500", "icon": true, "red": false, "tooltip": "40/500"}
  {"cmd": "hide"}
  {"cmd": "quit"}
Events are written to stdout, one per line: ready, click, enter, leave.

The window is a POPUP (override-redirect) window: it never takes the keyboard focus.
"""
import json
import os
import sys

os.environ["GDK_BACKEND"] = "x11"

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

RADIUS = 8
ICON_SIZE = 18
CSS = f"""
window {{ background: transparent; }}
button.tkn {{
    border-radius: {RADIUS}px; border: none; box-shadow: none; background-image: none;
    background-color: #1f6aa5; color: white; font-weight: bold; font-size: 13px;
    padding: 5px 12px; min-height: 0; min-width: 0;
}}
button.tkn:hover {{ background-color: #144870; }}
button.tkn.icon-only {{ padding: 6px; }}
button.tkn.red {{ background-color: #b3261e; }}
button.tkn.red:hover {{ background-color: #8c1d18; }}
"""


def emit(event):
    print(event, flush=True)


class Button:
    def __init__(self, icon_path):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.window = Gtk.Window(type=Gtk.WindowType.POPUP)
        visual = self.window.get_screen().get_rgba_visual()
        if visual is not None:
            self.window.set_visual(visual)
            self.window.set_app_paintable(True)
        self.button = Gtk.Button()
        self.button.get_style_context().add_class("tkn")
        self.button.set_can_focus(False)
        box = Gtk.Box(spacing=6)
        self.image = Gtk.Image()
        try:
            self.image.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(icon_path, ICON_SIZE, ICON_SIZE))
        except GLib.Error:
            pass
        self.label = Gtk.Label()
        box.pack_start(self.image, False, False, 0)
        box.pack_start(self.label, False, False, 0)
        self.button.add(box)
        self.window.add(self.button)
        self.button.connect("clicked", lambda _b: emit("click"))
        self.button.connect("enter-notify-event", lambda *_a: emit("enter"))
        self.button.connect("leave-notify-event", lambda *_a: emit("leave"))

    def show(self, x, y, bounds, centre, text, icon, red, tooltip):
        context = self.button.get_style_context()
        for name, on in (("red", red), ("icon-only", not text)):
            (context.add_class if on else context.remove_class)(name)
        self.image.set_visible(icon)
        self.image.set_no_show_all(not icon)
        self.label.set_text(text or "")
        self.label.set_visible(bool(text))
        self.label.set_no_show_all(not text)
        self.button.set_tooltip_text(tooltip or None)
        self.window.resize(1, 1)  # shrink to the new content
        self.button.show_all()
        natural = self.window.get_preferred_size()[1]
        width, height = natural.width, natural.height
        if centre:
            x, y = x - width // 2, y - height
        if bounds:
            bx, by, bw, bh = bounds
            x = max(bx, min(bx + bw - width, x))
            y = max(by, min(by + bh - height, y))
        self.window.move(int(x), int(y))
        self.window.show_all()

    def hide(self):
        self.window.hide()


def main():
    button = Button(sys.argv[1] if len(sys.argv) > 1 else "")

    def on_input(source, _condition):
        line = source.readline()
        if not line:  # the notifier went away
            Gtk.main_quit()
            return False
        try:
            message = json.loads(line)
        except ValueError:
            return True
        command = message.get("cmd")
        if command == "show":
            button.show(message.get("x", 0), message.get("y", 0), message.get("bounds"), message.get("centre", False),
                        message.get("text", ""), message.get("icon", True), message.get("red", False),
                        message.get("tooltip", ""))
        elif command == "hide":
            button.hide()
        elif command == "quit":
            Gtk.main_quit()
            return False
        return True

    GLib.io_add_watch(sys.stdin, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, on_input)
    emit("ready")
    Gtk.main()


if __name__ == "__main__":
    main()

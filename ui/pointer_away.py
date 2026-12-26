"""Tell when the mouse pointer has moved far away from a GTK window (the translator window).

"Far away": more than `distance` px from the window's edges. It only counts once the pointer has
been near the window (within `distance`), so a window that opens away from the pointer (e.g. from a
keyboard shortcut) doesn't close at once.

- KDE Plasma (Wayland and X11): a small KWin script watches the pointer (workspace.cursorPos) and
  the window (found by process id and title), and calls back over D-Bus. On Wayland a program can
  only see the pointer over its own windows, so KWin has to do it.
- Other X11 desktops: the pointer position is read from GDK every POLL_MS.
- Other Wayland desktops: not available (the window still closes on a click outside).

Runs in the GTK main loop (GLib), like the window.
"""
import os
import tempfile

from gi.repository import Gdk, Gio, GLib

import app_config
from ui import active_screen

POLL_MS = 100
OBJECT_PATH = "/org/togglekeys/TranslatorAway"
INTERFACE = "org.togglekeys.TranslatorAway"
INTROSPECTION = f"""<node><interface name="{INTERFACE}"><method name="Away"/></interface></node>"""
SCRIPTING = ("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting")
SCRIPT = """
var armed = false, done = false;
function me() {
    var ws = workspace.windowList ? workspace.windowList() : workspace.clientList();
    for (var i = 0; i < ws.length; i++)
        if (ws[i].pid == %(pid)d && ws[i].caption == %(title)s) return ws[i];
    return null;
}
function check() {
    if (done) return;
    var w = me();
    if (!w) return;
    var g = w.frameGeometry, p = workspace.cursorPos;
    var dx = Math.max(g.x - p.x, 0, p.x - (g.x + g.width));
    var dy = Math.max(g.y - p.y, 0, p.y - (g.y + g.height));
    if (dx * dx + dy * dy <= %(distance)d * %(distance)d) { armed = true; return; }
    if (armed) {
        done = true;
        callDBus(%(service)s, "%(path)s", "%(interface)s", "Away");
    }
}
workspace.cursorPosChanged.connect(check);
check();
"""


def _js_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


class AwayWatcher:
    def __init__(self, window, title, distance, on_away):
        """window: the Gtk.Window; title: its title (KWin finds it by it); on_away: () -> None,
        called once in the GTK main loop when the pointer is far away."""
        self.window = window
        self.title = title
        self.distance = distance
        self.on_away = on_away
        self._bus = None
        self._registration = None
        self._plugin = f"toggle-keys-notifier-translator-away-{os.getpid()}"
        self._script_loaded = False
        self._poll_id = None
        self._armed = False

    # ---- public ---------------------------------------------------------
    def start(self):
        """Start watching (again: a restart needs the pointer to come near first)."""
        self.stop()
        self._armed = False
        if self._start_kwin():
            return
        if not active_screen.is_wayland_session():
            self._poll_id = GLib.timeout_add(POLL_MS, self._poll)

    def stop(self):
        if self._poll_id is not None:
            GLib.source_remove(self._poll_id)
            self._poll_id = None
        if self._script_loaded:
            self._script_loaded = False
            try:
                self._call(*SCRIPTING, "unloadScript", GLib.Variant("(s)", (self._plugin,)), "(b)")
            except Exception as e:
                app_config.log("translator: could not unload the KWin script:", e)

    # ---- KDE: KWin script ---------------------------------------------------
    def _call(self, dest, path, interface, method, args=None, reply=None):
        result = self._bus.call_sync(dest, path, interface, method, args,
                                     GLib.VariantType.new(reply) if reply else None,
                                     Gio.DBusCallFlags.NONE, 2000, None)
        return result.unpack() if result is not None else None

    def _start_kwin(self):
        try:
            if self._bus is None:
                self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                self._call("org.kde.KWin", "/Scripting", "org.freedesktop.DBus.Peer", "Ping")
                node = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION)
                self._registration = self._bus.register_object(OBJECT_PATH, node.interfaces[0],
                                                               self._on_call, None, None)
            script = SCRIPT % {"pid": os.getpid(), "title": _js_string(self.title), "distance": self.distance,
                               "service": _js_string(self._bus.get_unique_name()), "path": OBJECT_PATH,
                               "interface": INTERFACE}
            fd, path = tempfile.mkstemp(prefix="tkn-translator-away-", suffix=".js")
            try:
                with os.fdopen(fd, "w") as f:
                    f.write(script)
                self._call(*SCRIPTING, "unloadScript", GLib.Variant("(s)", (self._plugin,)), "(b)")
                (script_id,) = self._call(*SCRIPTING, "loadScript", GLib.Variant("(ss)", (path, self._plugin)), "(i)")
                if script_id < 0:
                    return False
                self._script_loaded = True
                self._call("org.kde.KWin", f"/Scripting/Script{script_id}", "org.kde.kwin.Script", "run")
            finally:
                os.unlink(path)
            return True
        except Exception:
            # Not KDE (no KWin on the bus) or no session bus.
            if self._registration is not None and self._bus is not None:
                self._bus.unregister_object(self._registration)
            self._bus = self._registration = None
            self._script_loaded = False
            return False

    def _on_call(self, _conn, _sender, _path, _interface, method, _params, invocation):
        invocation.return_value(None)
        if method == "Away":
            GLib.idle_add(self._away)

    # ---- X11: poll the pointer ----------------------------------------------
    def _poll(self):
        gdk_window = self.window.get_window()
        if gdk_window is None:
            return True
        frame = gdk_window.get_frame_extents()
        _screen, x, y = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
        dx = max(frame.x - x, 0, x - (frame.x + frame.width))
        dy = max(frame.y - y, 0, y - (frame.y + frame.height))
        if dx * dx + dy * dy <= self.distance ** 2:
            self._armed = True
        elif self._armed:
            self._poll_id = None
            self._away()
            return False
        return True

    def _away(self):
        self.on_away()
        return False

"""Tray icon for Linux as a StatusNotifierItem (SNI), with its menu over D-Bus (dbusmenu).

pystray's AppIndicator backend cannot react to a left click (the desktop opens the menu
instead), so the notifier talks to the desktop's tray itself: KDE Plasma, Xfce, Cinnamon, and
GNOME with the AppIndicator extension show SNI icons, call Activate on a left click and show
the menu on a right click. Without an SNI tray (no org.kde.StatusNotifierWatcher) start fails
and ui/tray.py falls back to pystray.

Everything runs in its own thread with a private D-Bus connection and main loop; the callbacks
(on_activate and the menu items) are called in that thread, so they only queue actions.
"""
import os
import threading

from gi.repository import Gio, GLib

ITEM_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"
WATCHER = "org.kde.StatusNotifierWatcher"
ICON_SIZES = (16, 22, 24, 32, 48, 64)

ITEM_XML = """<node><interface name="org.kde.StatusNotifierItem">
  <property name="Category" type="s" access="read"/>
  <property name="Id" type="s" access="read"/>
  <property name="Title" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="WindowId" type="i" access="read"/>
  <property name="IconName" type="s" access="read"/>
  <property name="IconPixmap" type="a(iiay)" access="read"/>
  <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
  <property name="ItemIsMenu" type="b" access="read"/>
  <property name="Menu" type="o" access="read"/>
  <method name="ContextMenu"><arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/></method>
  <method name="Activate"><arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/></method>
  <method name="SecondaryActivate"><arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/></method>
  <method name="Scroll"><arg name="delta" type="i" direction="in"/><arg name="orientation" type="s" direction="in"/></method>
  <signal name="NewIcon"/><signal name="NewToolTip"/><signal name="NewStatus"><arg type="s"/></signal>
</interface></node>"""

MENU_XML = """<node><interface name="com.canonical.dbusmenu">
  <property name="Version" type="u" access="read"/>
  <property name="TextDirection" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="IconThemePath" type="as" access="read"/>
  <method name="GetLayout">
    <arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
    <arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/>
  </method>
  <method name="GetGroupProperties">
    <arg type="ai" direction="in"/><arg type="as" direction="in"/><arg type="a(ia{sv})" direction="out"/>
  </method>
  <method name="GetProperty">
    <arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/>
  </method>
  <method name="Event">
    <arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/><arg type="u" direction="in"/>
  </method>
  <method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
  <method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
  <method name="AboutToShowGroup">
    <arg type="ai" direction="in"/><arg type="ai" direction="out"/><arg type="ai" direction="out"/>
  </method>
  <signal name="ItemsPropertiesUpdated"><arg type="a(ia{sv})"/><arg type="a(ias)"/></signal>
  <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
</interface></node>"""


def _pixmaps(image):
    """The icon (a PIL image) in a few sizes as SNI wants it: (width, height, ARGB32 big-endian
    bytes)."""
    from PIL import Image
    image = image.convert("RGBA")
    pixmaps = []
    for size in ICON_SIZES:
        scaled = image.resize((size, size), Image.LANCZOS)
        r, g, b, a = scaled.split()
        pixmaps.append((size, size, Image.merge("RGBA", (a, r, g, b)).tobytes()))
    return pixmaps


class SniTray:
    def __init__(self, title, image, items, on_activate, start_timeout=3.0):
        """image: the icon (PIL); items: () -> [(label, callback) or None (a separator)], read
        when the menu is shown; on_activate: (x, y) -> None, for a left click at that screen
        position. Raises RuntimeError without an SNI tray."""
        self.title = title
        self.items = items
        self.on_activate = on_activate
        self._pixmaps = _pixmaps(image)
        self._bus_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self._revision = 1
        self._callbacks = {}      # menu item id -> callback (of the layout last sent)
        self._conn = None
        self._loop = None
        self._error = None
        self._ready = threading.Event()
        threading.Thread(target=self._serve, name="sni-tray", daemon=True).start()
        if not self._ready.wait(start_timeout):
            raise RuntimeError("the tray did not answer")
        if self._error is not None:
            raise RuntimeError(self._error)

    # ---- connection ------------------------------------------------------
    def _serve(self):
        context = GLib.MainContext.new()
        context.push_thread_default()
        try:
            address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
            flags = (Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
                     | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION)
            conn = Gio.DBusConnection.new_for_address_sync(address, flags, None, None)
            item = Gio.DBusNodeInfo.new_for_xml(ITEM_XML).interfaces[0]
            menu = Gio.DBusNodeInfo.new_for_xml(MENU_XML).interfaces[0]
            conn.register_object(ITEM_PATH, item, self._item_call, self._item_property, None)
            conn.register_object(MENU_PATH, menu, self._menu_call, self._menu_property, None)
            conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                           "RequestName", GLib.Variant("(su)", (self._bus_name, 4)),  # 4: do not queue
                           GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 2000, None)
            self._conn = conn
            self._register()   # raises when there is no SNI tray
            # The tray (e.g. plasmashell) restarted: register again.
            conn.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged",
                                  "/org/freedesktop/DBus", WATCHER, Gio.DBusSignalFlags.NONE,
                                  self._on_watcher_changed)
        except Exception as e:
            self._error = f"no StatusNotifierItem tray: {e}"
            self._ready.set()
            return
        self._loop = GLib.MainLoop.new(context, False)
        self._ready.set()
        self._loop.run()

    def _register(self):
        self._conn.call_sync(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem",
                             GLib.Variant("(s)", (self._bus_name,)), None, Gio.DBusCallFlags.NONE, 2000, None)

    def _on_watcher_changed(self, _conn, _sender, _path, _iface, _signal, params):
        _name, _old, new = params.unpack()
        if new:
            try:
                self._register()
            except Exception:
                pass

    def refresh(self):
        """Ask the tray to read the menu again (e.g. an item was hidden)."""
        self._revision += 1
        if self._conn is not None:
            try:
                self._conn.emit_signal(None, MENU_PATH, "com.canonical.dbusmenu", "LayoutUpdated",
                                       GLib.Variant("(ui)", (self._revision, 0)))
            except Exception:
                pass

    def set_icon(self, image):
        self._pixmaps = _pixmaps(image)
        if self._conn is not None:
            try:
                self._conn.emit_signal(None, ITEM_PATH, "org.kde.StatusNotifierItem", "NewIcon", None)
            except Exception:
                pass

    def stop(self):
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close_sync(None)   # the tray removes the icon when its name goes away
            except Exception:
                pass
        if self._loop is not None:
            self._loop.quit()

    # ---- org.kde.StatusNotifierItem --------------------------------------
    def _item_property(self, _conn, _sender, _path, _iface, name):
        values = {
            "Category": ("s", "ApplicationStatus"),
            "Id": ("s", "toggle_keys_notifier"),
            "Title": ("s", self.title),
            "Status": ("s", "Active"),
            "WindowId": ("i", 0),
            "IconName": ("s", ""),
            "IconPixmap": ("a(iiay)", self._pixmaps),
            "ToolTip": ("(sa(iiay)ss)", ("", [], self.title, "")),
            "ItemIsMenu": ("b", False),   # a left click calls Activate instead of opening the menu
            "Menu": ("o", MENU_PATH),
        }
        if name in values:
            return GLib.Variant(*values[name])
        return None

    def _item_call(self, _conn, _sender, _path, _iface, method, params, invocation):
        if method == "Activate":
            try:
                self.on_activate(*params.unpack())
            except Exception:
                pass
        invocation.return_value(None)   # ContextMenu, SecondaryActivate, Scroll: nothing to do

    # ---- com.canonical.dbusmenu ------------------------------------------
    def _menu_property(self, _conn, _sender, _path, _iface, name):
        values = {"Version": ("u", 3), "TextDirection": ("s", "ltr"), "Status": ("s", "normal"),
                  "IconThemePath": ("as", [])}
        if name in values:
            return GLib.Variant(*values[name])
        return None

    def _entries(self):
        """[(id, properties)] of the current menu items; remembers their callbacks."""
        entries, callbacks = [], {}
        for number, entry in enumerate(self.items(), start=1):
            if entry is None:
                entries.append((number, {"type": GLib.Variant("s", "separator")}))
                continue
            label, callback = entry
            callbacks[number] = callback
            entries.append((number, {"label": GLib.Variant("s", label), "enabled": GLib.Variant("b", True),
                                     "visible": GLib.Variant("b", True)}))
        self._callbacks = callbacks
        return entries

    def _menu_call(self, _conn, _sender, _path, _iface, method, params, invocation):
        try:
            if method == "GetLayout":
                children = [GLib.Variant("(ia{sv}av)", (number, props, [])) for number, props in self._entries()]
                root = (0, {"children-display": GLib.Variant("s", "submenu")}, children)
                invocation.return_value(GLib.Variant("(u(ia{sv}av))", (self._revision, root)))
            elif method == "GetGroupProperties":
                ids = set(params.unpack()[0])
                group = [(number, props) for number, props in self._entries() if not ids or number in ids]
                if not ids or 0 in ids:
                    group.insert(0, (0, {"children-display": GLib.Variant("s", "submenu")}))
                invocation.return_value(GLib.Variant("(a(ia{sv}))", (group,)))
            elif method == "GetProperty":
                number, name = params.unpack()
                props = dict(self._entries()).get(number, {})
                invocation.return_value(GLib.Variant("(v)", (props.get(name, GLib.Variant("s", "")),)))
            elif method == "Event":
                number, event, _data, _time = params.unpack()
                if event == "clicked":
                    self._click(number)
                invocation.return_value(None)
            elif method == "EventGroup":
                for number, event, _data, _time in params.unpack()[0]:
                    if event == "clicked":
                        self._click(number)
                invocation.return_value(GLib.Variant("(ai)", ([],)))
            elif method == "AboutToShow":
                invocation.return_value(GLib.Variant("(b)", (False,)))
            elif method == "AboutToShowGroup":
                invocation.return_value(GLib.Variant("(aiai)", ([], [])))
            else:
                invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)
        except Exception as e:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.Failed", str(e))

    def _click(self, number):
        callback = self._callbacks.get(number)
        if callback is not None:
            try:
                callback()
            except Exception:
                pass

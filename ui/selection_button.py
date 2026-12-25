"""The "Translate" button that appears next to the mouse pointer when text is selected.

Off by default (the "selection_button" setting). The button shows how many characters are
selected against the translation limit (e.g. "Translate · 812/5000"), so the selected text is
read when a selection is made, only to count it: it is counted in memory and dropped at once,
never stored, logged or sent. It is translated only when the button is clicked (translate.py).
Selections marked sensitive (password managers) are never read; empty and non-text selections
get no button.

How a new selection is noticed:
- Linux, Wayland: `wl-paste --primary --type text --watch` (needs the data-control protocol:
  KDE Plasma, wlroots desktops such as Sway or Hyprland; not GNOME). wl-clipboard passes the
  selection's state to the watch command (a tiny Python counter): only "data" is counted.
  "sensitive", "nil" and "clear" are not read.
- Linux, X11: the XFIXES extension reports when the PRIMARY selection changes owner; the text is
  counted when the selection has settled.
- Windows: there is no "selected text"; the button appears when text is *copied* (Ctrl+C).

Where the button appears: next to the mouse pointer, since no program can know where another
program's selected text is (with mouse selection the pointer is at its end). On KDE Wayland the
pointer position comes from KWin (a tiny KWin script reports it over D-Bus); on X11 and Windows
from Tk. Elsewhere it appears where the key popups appear.

When it hides: a selection that is cancelled (clicked away) is not reported by the system (the
text stays selected for middle-click pasting), so the button hides when the pointer moves away
from it (KWin reports that on KDE Wayland; Tk on X11 and Windows), and after SHOW_MS at the latest.
"""
import json
import os
import platform
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import customtkinter as ctk
from PIL import Image

import app_config
import translator
from ui import position, rounded

DEBOUNCE_MS = 450          # wait until the selection stops changing (dragging)
SHOW_MS = 4000             # hidden again after this long (not while the mouse is over it)
POINTER_TIMEOUT = 0.5      # seconds to wait for KWin's answer
OFFSET = (14, 18)          # from the pointer, so the button does not cover the text
AWAY_DISTANCE = 160        # px from where the button appeared: farther, and the button hides
# The translation box's Copy button records its copy in state.json ("own_copy_at", "own_copy"):
# a clipboard / selection change caused by it is not a new selection.
OWN_COPY_WINDOW = 3.0
# A clipboard manager (e.g. KDE's Klipper, "prevent empty clipboard") puts the old selection back
# right after it was cleared, e.g. when the app it came from closes: that is not a new selection.
# Klipper usually does it within ~4 ms, but it was seen taking 84 ms on a busy system. Firefox
# also clears its selection and sets the new one ~5-20 ms later (double-click, triple-click, a
# new selection over an old one), so timing alone cannot tell them apart: a selection within
# RESTORE_WINDOW of a clear is only ignored when it is the text Klipper puts back: its newest
# history entry, i.e. the clipboard (Ctrl+C) content, or the selection from before the clear.
# Compared by fingerprint; the text itself is not kept.
RESTORE_WINDOW = 0.5
TOO_LONG = "#b3261e"
TOO_LONG_HOVER = "#8c1d18"
PROBE_SECONDS = 0.5
ACCENT = "#1f6aa5"
BUTTON_RADIUS = 8
ICON_PATH = os.path.join(app_config.APP_DIR, "icons", "final", "translate.png")
ICON_SIZE = 18
GTK_START_TIMEOUT = 5.0
# TKN_DEBUG=1: print every selection event and decision to stderr (never the selected text).
DEBUG = bool(os.environ.get("TKN_DEBUG"))
_T0 = time.monotonic()


def _debug(*parts):
    if DEBUG:
        print(f"[selection {time.monotonic() - _T0:8.3f}]", *parts, file=sys.stderr, flush=True)
ACCENT_HOVER = "#144870"


def _wayland():
    return platform.system() == "Linux" and bool(os.environ.get("WAYLAND_DISPLAY"))


# Run by wl-paste for every selection change: prints "<state> <characters> <bytes> <fingerprint>".
# The text (on stdin) is only read for state "data", counted like translator.get_text() does
# (stripped), fingerprinted (to recognise a clipboard manager putting the same text back) and
# dropped.
_COUNTER = ("import os,sys,hashlib\n"
            "s=os.environ.get('CLIPBOARD_STATE','data')\n"
            "t=sys.stdin.buffer.read().decode('utf-8','replace').strip() if s=='data' else ''\n"
            "b=t.encode('utf-8')\n"
            "print(s,len(t),len(b),hashlib.blake2b(b,digest_size=8).hexdigest(),flush=True)\n")


def _watch_command():
    return ["wl-paste", "--primary", "--type", "text", "--watch", sys.executable, "-I", "-S", "-c", _COUNTER]


def _fingerprint(data):
    import hashlib
    return hashlib.blake2b(data, digest_size=8).hexdigest()


def _clipboard_fingerprint():
    """Fingerprint of the clipboard's text (Wayland), like the counter's; None if unavailable."""
    try:
        result = subprocess.run(["wl-paste", "--no-newline", "--type", "text"], capture_output=True,
                                timeout=1, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return _fingerprint(result.stdout.decode("utf-8", "replace").strip().encode("utf-8"))


def _own_copy(fingerprint=None):
    """True if the translation box's Copy button copied this (just now)."""
    state = app_config.load_state()
    copied_at = state.get("own_copy_at")
    if not isinstance(copied_at, (int, float)) or not 0 <= time.time() - copied_at < OWN_COPY_WINDOW:
        return False
    return fingerprint is None or fingerprint == state.get("own_copy")


def _count(text):
    """(characters, UTF-8 bytes) of the text as it would be translated."""
    text = (text or "").strip()
    return len(text), len(text.encode("utf-8"))


# --------------------------------------------------------------------------- #
# Is it supported here?
# --------------------------------------------------------------------------- #
def support():
    """(supported, reason when not). May take PROBE_SECONDS on Wayland."""
    system = platform.system()
    if system == "Windows":
        return True, ""
    if system != "Linux":
        return False, "not available on this system"
    if _wayland():
        if shutil.which("wl-paste") is None:
            return False, "needs wl-clipboard (wl-paste)"
        try:
            proc = subprocess.Popen(_watch_command(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        except OSError as e:
            return False, str(e)
        try:
            proc.wait(PROBE_SECONDS)
            return False, "your desktop does not report text selections (e.g. GNOME on Wayland)"
        except subprocess.TimeoutExpired:  # still watching: supported
            return True, ""
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    try:
        from Xlib import display
        d = display.Display()
        ok = d.has_extension("XFIXES")
        d.close()
        return (True, "") if ok else (False, "the X server has no XFIXES extension")
    except Exception as e:
        return False, f"X11 selection watching is not available ({type(e).__name__})"


# --------------------------------------------------------------------------- #
# Noticing selections (background threads -> queue)
# --------------------------------------------------------------------------- #
class _WaylandWatch:
    def __init__(self, events):
        self.events = events
        self.proc = None

    def start(self):
        self.proc = subprocess.Popen(_watch_command(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True)
        threading.Thread(target=self._read, args=(self.proc,), name="selection-watch", daemon=True).start()

    def _read(self, proc):
        first = True
        for line in proc.stdout:
            if first:  # the watch reports the current selection when it starts
                first = False
                continue
            parts = line.split()
            if not parts:
                continue
            numbers = [int(p) for p in parts[1:3] if p.isdigit()]
            count = tuple(numbers) if len(numbers) == 2 else None
            fingerprint = parts[3] if len(parts) > 3 else None
            self.events.put((parts[0], count, time.monotonic(), fingerprint))

    def stop(self):
        if self.proc is not None:
            self.proc.terminate()
            self.proc = None


class _X11Watch:
    def __init__(self, events):
        self.events = events
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._run, name="selection-watch", daemon=True).start()

    def _run(self):
        import select
        from Xlib import X, display
        from Xlib.ext import xfixes
        d = display.Display()
        d.xfixes_query_version()
        d.xfixes_select_selection_input(d.screen().root, d.get_atom("PRIMARY"),
                                        xfixes.XFixesSetSelectionOwnerNotifyMask)
        d.flush()
        while not self._stop.is_set():
            if not d.pending_events() and not select.select([d.fileno()], [], [], 0.5)[0]:
                continue
            while d.pending_events():
                event = d.next_event()
                # an XFIXES sub-event: extension_event.SetSelectionOwnerNotify is (type, sub_code)
                if (event.type, getattr(event, "sub_code", None)) == d.extension_event.SetSelectionOwnerNotify:
                    self.events.put(("clear", 0, time.monotonic(), None) if event.owner == X.NONE
                                    else ("data", None, time.monotonic(), None))
        d.close()

    def stop(self):
        self._stop.set()


class _WindowsWatch:
    """Copying text changes the clipboard sequence number (polled from the Tk thread)."""

    def __init__(self, events):
        import ctypes
        self.events = events
        self._user32 = ctypes.WinDLL("user32")
        self._last = None

    def start(self):
        self._last = self._user32.GetClipboardSequenceNumber()

    def poll(self):
        number = self._user32.GetClipboardSequenceNumber()
        if number != self._last:
            self._last = number
            if not _own_copy():
                self.events.put(("data", None, time.monotonic(), None))   # counted from the clipboard later

    def stop(self):
        pass


# --------------------------------------------------------------------------- #
# Pointer position on KDE Wayland (KWin script -> D-Bus call back to us)
# --------------------------------------------------------------------------- #
class _KWinPointer:
    INTERFACE = "dev.freehour.ToggleKeysNotifier.Pointer"
    PATH = "/dev/freehour/ToggleKeysNotifier/Pointer"
    XML = f"""<node><interface name="{INTERFACE}">
      <method name="Report"><arg type="i" name="x" direction="in"/><arg type="i" name="y" direction="in"/></method>
      <method name="Away"><arg type="i" name="watch" direction="in"/></method>
    </interface></node>"""

    def __init__(self):
        from gi.repository import Gio, GLib
        self.Gio, self.GLib = Gio, GLib
        self._answer = queue.Queue()
        self._ready = threading.Event()
        self._conn = None
        self.plugin = f"tkn_pointer_{os.getpid()}"
        self.away_plugin = f"tkn_away_{os.getpid()}"
        self.away = queue.Queue()      # watch numbers whose pointer moved away
        self._away_jobs = queue.Queue()
        threading.Thread(target=self._serve, name="kwin-pointer", daemon=True).start()
        if not self._ready.wait(2) or self._conn is None:
            raise RuntimeError("could not connect to the session bus")
        if not self._kwin_running():
            raise RuntimeError("KWin is not running")
        threading.Thread(target=self._away_worker, name="kwin-away", daemon=True).start()

    def _serve(self):
        Gio, GLib = self.Gio, self.GLib
        context = GLib.MainContext.new()
        context.push_thread_default()
        try:
            # A private connection, so its messages are handled in this thread's main loop.
            address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
            flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
            conn = Gio.DBusConnection.new_for_address_sync(address, flags, None, None)
            info = Gio.DBusNodeInfo.new_for_xml(self.XML).interfaces[0]
            conn.register_object(self.PATH, info, self._on_call, None, None)
            self._conn = conn
        except Exception as e:
            app_config.log("selection button: no D-Bus for the pointer position:", e)
        self._ready.set()
        if self._conn is not None:
            GLib.MainLoop.new(context, False).run()

    def _on_call(self, conn, sender, path, interface, method, params, invocation):
        if method == "Report":
            self._answer.put(tuple(params.unpack()))
        elif method == "Away":
            self.away.put(params.unpack()[0])
        invocation.return_value(None)

    def _call(self, path, interface, method, args=None, reply=None):
        GLib = self.GLib
        result = self._conn.call_sync("org.kde.KWin", path, interface, method, args,
                                      GLib.VariantType.new(reply) if reply else None,
                                      self.Gio.DBusCallFlags.NONE, 2000, None)
        return result.unpack() if result is not None else None

    def _kwin_running(self):
        try:
            self._call("/Scripting", "org.kde.kwin.Scripting", "isScriptLoaded",
                       self.GLib.Variant("(s)", (self.plugin,)), "(b)")
            return True
        except Exception:
            return False

    def watch_away(self, watch, x, y, distance):
        """Report `watch` (to .away) once the pointer is more than `distance` px from (x, y).
        A KWin script listens for pointer moves, so nothing is polled; stop_watch() removes it."""
        self._away_jobs.put((watch, x, y, distance))

    def stop_watch(self):
        self._away_jobs.put(None)

    def close(self):
        """Remove the "away" script now (the app is stopping; the worker may not get to it)."""
        self._away_jobs.put(None)
        try:
            self._call("/Scripting", "org.kde.kwin.Scripting", "unloadScript",
                       self.GLib.Variant("(s)", (self.away_plugin,)), "(b)")
        except Exception:
            pass

    def _away_worker(self):
        """Loads and unloads the "away" script in order, off the Tk thread (D-Bus calls)."""
        GLib = self.GLib
        scripting = ("/Scripting", "org.kde.kwin.Scripting")
        loaded = False
        while True:
            job = self._away_jobs.get()
            while not self._away_jobs.empty():   # only the latest wish counts
                job = self._away_jobs.get_nowait()
            try:
                if loaded:
                    self._call(*scripting, "unloadScript", GLib.Variant("(s)", (self.away_plugin,)), "(b)")
                    loaded = False
                if job is None:
                    continue
                watch, x, y, distance = job
                script = (f"var done = false;\n"
                          f"function check() {{\n"
                          f"    if (done) return;\n"
                          f"    var p = workspace.cursorPos, dx = p.x - ({int(x)}), dy = p.y - ({int(y)});\n"
                          f"    if (dx * dx + dy * dy > {int(distance) ** 2}) {{\n"
                          f"        done = true;\n"
                          f'        callDBus("{self._conn.get_unique_name()}", "{self.PATH}", "{self.INTERFACE}",'
                          f' "Away", {int(watch)});\n'
                          f"    }}\n"
                          f"}}\n"
                          f"workspace.cursorPosChanged.connect(check);\n")
                fd, path = tempfile.mkstemp(prefix="tkn-away-", suffix=".js")
                try:
                    with os.fdopen(fd, "w") as f:
                        f.write(script)
                    (script_id,) = self._call(*scripting, "loadScript",
                                              GLib.Variant("(ss)", (path, self.away_plugin)), "(i)")
                    if script_id >= 0:
                        loaded = True
                        self._call(f"/Scripting/Script{script_id}", "org.kde.kwin.Script", "run")
                finally:
                    os.unlink(path)
            except Exception as e:
                app_config.log("selection button: could not watch the pointer:", e)

    def query(self):
        """(x, y) of the pointer, or None."""
        GLib = self.GLib
        while not self._answer.empty():
            self._answer.get_nowait()
        script = (f'callDBus("{self._conn.get_unique_name()}", "{self.PATH}", "{self.INTERFACE}", "Report", '
                  "workspace.cursorPos.x, workspace.cursorPos.y);\n")
        fd, path = tempfile.mkstemp(prefix="tkn-pointer-", suffix=".js")
        try:
            with os.fdopen(fd, "w") as f:
                f.write(script)
            scripting = ("/Scripting", "org.kde.kwin.Scripting")
            self._call(*scripting, "unloadScript", GLib.Variant("(s)", (self.plugin,)), "(b)")
            (script_id,) = self._call(*scripting, "loadScript", GLib.Variant("(ss)", (path, self.plugin)), "(i)")
            if script_id < 0:
                return None
            self._call(f"/Scripting/Script{script_id}", "org.kde.kwin.Script", "run")
            try:
                return self._answer.get(timeout=POINTER_TIMEOUT)
            except queue.Empty:
                return None
            finally:
                self._call(*scripting, "unloadScript", GLib.Variant("(s)", (self.plugin,)), "(b)")
        except Exception as e:
            app_config.log("selection button: could not get the pointer position:", e)
            return None
        finally:
            os.unlink(path)


# --------------------------------------------------------------------------- #
# The button (Tk main thread)
# --------------------------------------------------------------------------- #
class SelectionButton:
    def __init__(self, root, theme, on_click):
        """root: the notifier's Tk root; theme: () -> colours; on_click: starts the translator."""
        self.root = root
        self.theme = theme
        self.on_click = on_click
        self.events = queue.Queue()
        self.pointers = queue.Queue()
        self.running = False
        self._watch = None
        self._kwin = None
        self._window = None
        self._debounce_job = None
        self._hide_job = None
        self._hovered = False
        self._query_id = 0
        self._anchor = None   # pointer position where the button appeared (None: unknown)
        self._away_watch = 0  # number of the KWin "away" watch for the button shown now
        self._cleared_at = 0.0
        self._fingerprint = None          # of the latest selection
        self._before_clear = None         # fingerprint of the selection before the latest clear
        self._count = None   # (characters, bytes) of the selection (None: count when settled)
        self._gtk = None     # GTK button helper (Linux), else the CustomTkinter button
        self.ui_events = queue.Queue()   # click / enter / leave from the GTK helper

    # ---- lifecycle -----------------------------------------------------
    def start(self):
        if self.running:
            return True
        try:
            if platform.system() == "Windows":
                self._watch = _WindowsWatch(self.events)
            elif _wayland():
                self._watch = _WaylandWatch(self.events)
                try:
                    self._kwin = _KWinPointer()
                except Exception as e:  # not KDE: the button appears where the popups appear
                    app_config.log("selection button: pointer position not available:", e)
                    self._kwin = None
            else:
                self._watch = _X11Watch(self.events)
            self._watch.start()
            if platform.system() == "Linux":
                try:
                    self._gtk = _GtkButton(self.ui_events)
                except Exception as e:  # no GTK: the CustomTkinter button is used
                    app_config.log("selection button: using the Tk button:", e)
                    self._gtk = None
        except Exception as e:
            app_config.log("selection button not available:", e)
            self._watch = None
            return False
        self.running = True
        return True

    def stop(self):
        if self._watch is not None:
            self._watch.stop()
        self._watch = None
        self.running = False
        self.hide()
        if self._kwin is not None:
            self._kwin.close()
        if self._gtk is not None:
            self._gtk.close()
            self._gtk = None

    # ---- called every few ms from the notifier's poll loop --------------
    def poll(self):
        if not self.running:
            return
        if isinstance(self._watch, _WindowsWatch):
            self._watch.poll()
        while not self.events.empty():
            state, count, arrived, fingerprint = self.events.get_nowait()
            restored = False
            if state == "data" and arrived - self._cleared_at <= RESTORE_WINDOW:
                restored = (fingerprint is None or fingerprint == self._before_clear
                            or fingerprint == _clipboard_fingerprint())
            _debug(f"event {state} count={count} (arrived {time.monotonic() - arrived:.3f} s ago,"
                   f" {arrived - self._cleared_at:.3f} s after the last clear)"
                   + (f" -> {'restored by the clipboard manager' if restored else 'a new selection'}"
                      if state == "data" and arrived - self._cleared_at <= RESTORE_WINDOW else ""))
            if self._debounce_job is not None:
                self.root.after_cancel(self._debounce_job)
                self._debounce_job = None
            if state != "data":  # sensitive / nil / clear: no button
                if state in ("nil", "clear"):
                    self._before_clear = self._fingerprint
                self._fingerprint = None
                self._cleared_at = arrived
                self.hide(f"selection {state}")
                continue
            self._fingerprint = fingerprint
            if fingerprint is not None and _own_copy(fingerprint):
                _debug("  -> ignored: the translation box's own copy (clipboard synced to the selection)")
                continue
            if restored:
                _debug("  -> ignored: clipboard-manager restore")
                pass  # a clipboard manager put the old selection back: not a new selection
            elif count is not None and count[0] == 0:  # only spaces, nothing to translate
                self.hide("empty selection")
            else:
                _debug(f"  -> waiting {DEBOUNCE_MS} ms for the selection to settle")
                # Stays visible if it already is (browsers may report a selection twice); it is
                # moved and updated once the selection has settled.
                self._count = count
                self._debounce_job = self.root.after(DEBOUNCE_MS, self._selection_settled)
        while not self.ui_events.empty():
            event = self.ui_events.get_nowait()
            _debug(f"button {event}")
            if event == "click":
                self._clicked()
            elif event in ("enter", "leave"):
                self._hovered = event == "enter"
        self._check_pointer_away()
        while not self.pointers.empty():
            query_id, point = self.pointers.get_nowait()
            _debug(f"pointer {point} (query {query_id}, latest {self._query_id})")
            if query_id == self._query_id:
                self._show(point)

    def _selection_settled(self):
        self._debounce_job = None
        _debug(f"settled, count={self._count}")
        if self._count is None:  # X11 / Windows: count now (Tk thread), then forget the text
            if isinstance(self._watch, _WindowsWatch):
                text = self._tk_text(clipboard=True)
            else:
                text = self._tk_text(clipboard=False)
            self._count = _count(text)
            del text
            if self._count[0] == 0:
                self.hide("empty selection")
                return
        self._query_id += 1
        if self._kwin is not None:
            query_id = self._query_id
            threading.Thread(target=lambda: self.pointers.put((query_id, self._kwin.query())),
                             name="kwin-pointer-query", daemon=True).start()
        elif _wayland():
            self._show(None)  # pointer unknown on this desktop
        else:
            self._show(self.root.winfo_pointerxy())

    def _tk_text(self, clipboard):
        try:
            return self.root.clipboard_get() if clipboard else self.root.selection_get(selection="PRIMARY")
        except Exception:
            return ""

    # ---- window ----------------------------------------------------------
    def _label_info(self):
        """(text, red, tooltip) for the button.

        'Translate · 812/5000', or red 'Too long · 5005/5000' (clicking it does nothing). The
        limit is that of the service that will translate: Google's 5000 characters, or
        MyMemory's 500 bytes while Google is refusing requests (then bytes are counted).
        With the "Icon" style only the icon is shown, and the count is the tooltip."""
        chars, size = self._count or (0, 0)
        limit, unit = translator.current_limit()
        count = size if unit == "bytes" else chars
        self.too_long = count > limit
        full = f"Too long · {count}/{limit}" if self.too_long else f"Translate · {count}/{limit}"
        icon_only = app_config.load_settings().get("selection_button_style") == "icon"
        return ("" if icon_only else full), self.too_long, full

    def _place(self, point, width, height):
        """(x, y, monitor) for the top-left corner: next to the pointer, or (pointer unknown)
        bottom centre of the primary monitor, above where the key popups appear."""
        monitors = position.list_monitors()
        if point is not None:
            x, y = point[0] + OFFSET[0], point[1] + OFFSET[1]
            monitor = next((m for m in monitors if m.x <= point[0] < m.x + m.width
                            and m.y <= point[1] < m.y + m.height), None)
        else:
            monitor = position.primary_monitor(monitors)
            x = y = 0
            if monitor is not None:
                x = monitor.x + (monitor.width - width) // 2
                y = monitor.y + monitor.height - position.DEFAULT_BOTTOM_MARGIN - height - 10
        if monitor is not None:
            x = max(monitor.x, min(monitor.x + monitor.width - width, x))
            y = max(monitor.y, min(monitor.y + monitor.height - height, y))
        return int(x), int(y), monitor

    def _show(self, point):
        if not self.running:
            return
        text, red, tooltip = self._label_info()
        _debug(f"show at {point}: {tooltip!r}{' (red)' if red else ''} via {'GTK' if self._gtk else 'Tk'}")
        if self._gtk is not None and self._gtk.alive():
            monitors = position.list_monitors()
            if point is not None:
                monitor = next((m for m in monitors if m.x <= point[0] < m.x + m.width
                                and m.y <= point[1] < m.y + m.height), None)
                x, y, centre = point[0] + OFFSET[0], point[1] + OFFSET[1], False
            else:
                monitor = position.primary_monitor(monitors)
                x = monitor.x + monitor.width // 2 if monitor else 0
                y = monitor.y + monitor.height - position.DEFAULT_BOTTOM_MARGIN - 10 if monitor else 0
                centre = True
            bounds = [monitor.x, monitor.y, monitor.width, monitor.height] if monitor else None
            self._gtk.send(cmd="show", x=x, y=y, bounds=bounds, centre=centre, text=text, icon=True,
                           red=red, tooltip=tooltip)
        else:
            self._show_tk(point, text, red)
        self._schedule_hide(SHOW_MS)
        self._anchor = point
        if point is not None and self._kwin is not None:
            self._away_watch += 1
            self._kwin.watch_away(self._away_watch, point[0], point[1], AWAY_DISTANCE)

    def _check_pointer_away(self):
        """Hide the button once the pointer has moved away from it (not while it is over it)."""
        if self._anchor is None or self._hovered:
            return
        if self._kwin is not None:
            away = False
            while not self._kwin.away.empty():
                away = self._kwin.away.get_nowait() == self._away_watch or away
        elif _wayland():
            return  # the pointer position is not known here: only the timeout hides it
        else:
            try:
                x, y = self.root.winfo_pointerxy()
            except Exception:
                return
            away = (x - self._anchor[0]) ** 2 + (y - self._anchor[1]) ** 2 > AWAY_DISTANCE ** 2
        if away:
            self.hide("pointer moved away")

    # CustomTkinter button: Windows (rounded with SetWindowRgn), X11 (rounded with SHAPE), and
    # Linux without GTK (square on Wayland).
    def _create(self):
        window = ctk.CTkToplevel(self.root)
        window.withdraw()
        window.overrideredirect(True)          # no frame and no keyboard focus
        window.attributes("-topmost", True)
        # The window is the button: same colour, and its corners are rounded like the button's.
        window.configure(fg_color=ACCENT)
        try:
            icon = ctk.CTkImage(dark_image=Image.open(ICON_PATH), light_image=Image.open(ICON_PATH),
                                size=(ICON_SIZE, ICON_SIZE))
        except OSError:
            icon = None
        button = ctk.CTkButton(window, text="Translate", image=icon, compound="left", width=30, height=30,
                               corner_radius=BUTTON_RADIUS, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                               bg_color=ACCENT, text_color="white",
                               font=ctk.CTkFont(size=13, weight="bold"), command=self._clicked)
        button.pack()
        self._button = button
        for widget in (window, button):
            widget.bind("<Enter>", lambda _e: setattr(self, "_hovered", True), add="+")
            widget.bind("<Leave>", lambda _e: setattr(self, "_hovered", False), add="+")
        self._window = window

    def _show_tk(self, point, text, red):
        if self._window is None:
            self._create()
        window = self._window
        colour, hover = (TOO_LONG, TOO_LONG_HOVER) if red else (ACCENT, ACCENT_HOVER)
        self._button.configure(text=text, width=30 if not text else 92, fg_color=colour, hover_color=hover,
                               bg_color=colour)
        window.configure(fg_color=colour)
        window.update_idletasks()
        x, y, _monitor = self._place(point, window.winfo_reqwidth(), window.winfo_reqheight())
        window.geometry(f"+{x}+{y}")
        window.deiconify()
        rounded.round_corners(window, BUTTON_RADIUS)
        window.lift()

    def _schedule_hide(self, ms):
        if self._hide_job is not None:
            self.root.after_cancel(self._hide_job)
        self._hide_job = self.root.after(ms, self._hide_when_idle)

    def _hide_when_idle(self):
        self._hide_job = None
        if self._hovered:
            self._hide_job = self.root.after(1000, self._hide_when_idle)
            return
        self.hide("timeout")

    def hide(self, reason=""):
        if reason and self.visible:
            _debug(f"hide: {reason}")
        if self._hide_job is not None:
            self.root.after_cancel(self._hide_job)
            self._hide_job = None
        if self._gtk is not None:
            self._gtk.send(cmd="hide")
        if self._window is not None:
            self._window.withdraw()
        self._hovered = False
        if self._anchor is not None:
            self._anchor = None
            if self._kwin is not None:
                self._kwin.stop_watch()

    @property
    def visible(self):
        if self._gtk is not None and self._gtk.alive():
            return self._gtk.shown
        return self._window is not None and self._window.winfo_viewable() == 1

    def _clicked(self):
        if getattr(self, "too_long", False):
            return  # the translation services refuse it; the label says so
        self.hide("clicked")
        self.on_click()


class _GtkButton:
    """The GTK helper process (ui/gtk_selection_button.py): real rounded corners on Linux."""

    SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gtk_selection_button.py")

    def __init__(self, ui_events):
        self.ui_events = ui_events
        self.shown = False
        self.proc = subprocess.Popen([sys.executable, self.SCRIPT, ICON_PATH], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        ready = queue.Queue()
        threading.Thread(target=self._read, args=(ready,), name="gtk-button", daemon=True).start()
        try:
            ready.get(timeout=GTK_START_TIMEOUT)
        except queue.Empty:
            self.close()
            raise RuntimeError("the GTK button did not start (is PyGObject / GTK 3 installed?)") from None

    def _read(self, ready):
        for line in self.proc.stdout:
            event = line.strip()
            if event == "ready":
                ready.put(True)
            elif event:
                self.ui_events.put(event)

    def alive(self):
        return self.proc.poll() is None

    def send(self, **message):
        if not self.alive():
            return
        if message.get("cmd") in ("show", "hide"):
            self.shown = message["cmd"] == "show"
        try:
            self.proc.stdin.write(json.dumps(message) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def close(self):
        self.send(cmd="quit")
        try:
            self.proc.wait(1)
        except subprocess.TimeoutExpired:
            self.proc.kill()

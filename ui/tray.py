"""Tray icon (notification area) of the notifier, with "Open translator", "Translate selection",
"Open menu" and "Quit".

A left click opens the translator window (translate.py --window) while translation is turned
on, otherwise the menu; another left click closes the translator again.

- Linux: the app's own StatusNotifierItem (ui/sni_tray.py, over D-Bus with the distro's GObject
  bindings), since pystray's AppIndicator backend cannot react to a left click. It shows up in
  KDE Plasma, Xfce, Cinnamon, and in GNOME with the AppIndicator extension (on by default in
  Ubuntu). Without an SNI tray, pystray's AppIndicator backend is used (left click: the menu).
  pystray's plain X11 backend is not used: it has no menus, so there would be no "Quit".
- Windows: pystray (a left click runs the menu's default item).

The tray runs its own thread; the menu actions are only queued here and carried out by the Tk
main thread (Tk must not be used from other threads).
"""
import os
import platform
import queue
import subprocess
import sys
import threading

import app_config

OPEN_MENU = "open_menu"
TRANSLATE = "translate"
TRANSLATOR = "translator"
QUIT = "quit"
ICON_PATH = os.path.join(app_config.APP_DIR, "icons", "final", "light", "default.png")


def _import_pystray():
    if platform.system() == "Linux":
        os.environ.setdefault("PYSTRAY_BACKEND", "appindicator")
    import pystray
    return pystray


def is_supported():
    """Whether a tray icon with a menu can be shown on this system."""
    if platform.system() == "Linux":
        try:
            from gi.repository import Gio   # what ui/sni_tray.py needs
            return Gio is not None
        except Exception:
            pass
    try:
        _import_pystray()
        return True
    except Exception:
        return False


def _app_command(launcher_name, exe_name, script):
    """Command that starts one of the app's programs."""
    if app_config.IS_FROZEN:
        # Windows build: the programs sit next to each other
        return [os.path.join(os.path.dirname(sys.executable), exe_name)]
    launcher = os.path.join(app_config.APP_DIR, launcher_name)  # made by install.sh
    if os.path.isfile(launcher) and os.access(launcher, os.X_OK):
        return [launcher]
    return [sys.executable, os.path.join(app_config.APP_DIR, script)]


def menu_command():
    """Command that opens the menu (Settings / About) window."""
    return _app_command("toggle-keys-notifier-menu", app_config.WINDOWS_MENU_EXE, "menu.py")


def translate_command():
    """Command that translates the selected text (translate.py)."""
    return _app_command("toggle-keys-notifier-translate", app_config.WINDOWS_TRANSLATE_EXE, "translate.py")


def _start(cmd, what):
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        app_config.log(f"could not {what}:", e)


def open_menu():
    _start(menu_command(), "open the menu")


def open_translate():
    _start(translate_command(), "start the translator")


_translator = None   # the translator window's process, while it is open


def open_translator():
    """Open the translator window, or close it if it is open (left click on the tray icon)."""
    global _translator
    if _translator is not None and _translator.poll() is None:
        _translator.terminate()
        _translator = None
        return
    try:
        _translator = subprocess.Popen(translate_command() + ["--window"], stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       start_new_session=True)
    except OSError as e:
        _translator = None
        app_config.log("could not open the translator:", e)


def _translation_on():
    return bool(app_config.load_settings()["translation_enabled"])


class Tray:
    def __init__(self):
        self.actions = queue.Queue()   # OPEN_MENU / TRANSLATE / QUIT, read by the Tk main thread
        self._icon = None      # pystray
        self._sni = None       # ui/sni_tray.py (Linux)

    @property
    def running(self):
        return self._icon is not None or self._sni is not None

    def _left_click(self):
        self.actions.put(TRANSLATOR if _translation_on() else OPEN_MENU)

    def _sni_items(self):
        """The menu (read each time it is shown): the translation items only while it is on."""
        items = []
        if _translation_on():
            items += [("Open translator", lambda: self.actions.put(TRANSLATOR)),
                      ("Translate selection", lambda: self.actions.put(TRANSLATE))]
        return items + [("Open menu", lambda: self.actions.put(OPEN_MENU)), None,
                        ("Quit", lambda: self.actions.put(QUIT))]

    def start(self):
        if self.running:
            return True
        if platform.system() == "Linux":
            try:
                from ui.sni_tray import SniTray
                self._sni = SniTray(app_config.APP_NAME, ICON_PATH, self._sni_items, self._left_click)
                return True
            except Exception as e:
                app_config.log("tray: StatusNotifierItem not available, trying AppIndicator:", e)
                self._sni = None
        try:
            pystray = _import_pystray()
            from PIL import Image
            image = Image.open(ICON_PATH)
            on = lambda item: _translation_on()  # noqa: E731
            menu = pystray.Menu(
                # The default item is what a left click runs (Windows).
                pystray.MenuItem("Open translator", lambda icon, item: self.actions.put(TRANSLATOR),
                                 default=on, visible=on),
                pystray.MenuItem("Translate selection", lambda icon, item: self.actions.put(TRANSLATE),
                                 visible=on),
                pystray.MenuItem("Open menu", lambda icon, item: self.actions.put(OPEN_MENU),
                                 default=lambda item: not _translation_on()),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", lambda icon, item: self.actions.put(QUIT)),
            )
            self._icon = pystray.Icon("toggle_keys_notifier", image, app_config.APP_NAME, menu)
        except Exception as e:  # no tray support on this system
            app_config.log("tray icon not available:", e)
            self._icon = None
            return False
        threading.Thread(target=self._run, args=(self._icon,), name="tray", daemon=True).start()
        return True

    def refresh_menu(self):
        """Show or hide menu items after a setting changed (e.g. translation turned on)."""
        if self._sni is not None:
            self._sni.refresh()
        if self._icon is not None:
            try:
                self._icon.update_menu()
            except Exception as e:
                app_config.log("could not update the tray menu:", e)

    def _run(self, icon):
        try:
            icon.run()
        except Exception as e:
            app_config.log("tray icon stopped:", e)

    def stop(self):
        sni, self._sni = self._sni, None
        if sni is not None:
            sni.stop()
        icon, self._icon = self._icon, None
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass

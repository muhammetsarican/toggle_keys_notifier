"""Tray icon (notification area) of the notifier, with "Open menu" and "Quit".

Uses pystray: native on Windows. On Linux it uses the AppIndicator (StatusNotifierItem)
backend, which needs the distro's GObject bindings and AyatanaAppIndicator library
(install.sh installs them). It shows up in KDE Plasma, Xfce, Cinnamon, and in GNOME with
the AppIndicator extension (on by default in Ubuntu). pystray's plain X11 backend is not
used: it has no menus, so there would be no "Quit".

pystray runs its own thread; the menu actions are only queued here and carried out by the
Tk main thread (Tk must not be used from other threads).
"""
import os
import platform
import queue
import subprocess
import sys
import threading

import app_config

OPEN_MENU = "open_menu"
QUIT = "quit"


def _import_pystray():
    if platform.system() == "Linux":
        os.environ.setdefault("PYSTRAY_BACKEND", "appindicator")
    import pystray
    return pystray


def is_supported():
    """Whether a tray icon with a menu can be shown on this system."""
    try:
        _import_pystray()
        return True
    except Exception:
        return False


def menu_command():
    """Command that opens the menu (Settings / About) window."""
    if app_config.IS_FROZEN:
        # Windows build: the menu .exe sits next to the notifier .exe
        return [os.path.join(os.path.dirname(sys.executable), app_config.WINDOWS_MENU_EXE)]
    launcher = os.path.join(app_config.APP_DIR, "toggle-keys-notifier-menu")  # made by install.sh
    if os.path.isfile(launcher) and os.access(launcher, os.X_OK):
        return [launcher]
    return [sys.executable, os.path.join(app_config.APP_DIR, "menu.py")]


def open_menu():
    try:
        subprocess.Popen(menu_command(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        app_config.log("could not open the menu:", e)


class Tray:
    def __init__(self):
        self.actions = queue.Queue()   # OPEN_MENU / QUIT, read by the Tk main thread
        self._icon = None

    @property
    def running(self):
        return self._icon is not None

    def start(self):
        if self._icon is not None:
            return True
        try:
            pystray = _import_pystray()
            from PIL import Image
            image = Image.open(os.path.join(app_config.APP_DIR, "icons", "final", "light", "default.png"))
            menu = pystray.Menu(
                pystray.MenuItem("Open menu", lambda icon, item: self.actions.put(OPEN_MENU), default=True),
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

    def _run(self, icon):
        try:
            icon.run()
        except Exception as e:
            app_config.log("tray icon stopped:", e)

    def stop(self):
        icon, self._icon = self._icon, None
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass

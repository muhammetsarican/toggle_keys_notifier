import customtkinter as ctk
import tkinter
from PIL import Image
import os
import platform
import app_config
import sound
from ui import active_screen, position, rounded
from ui.tray import OPEN_MENU, QUIT, TRANSLATE, TRANSLATOR, Tray, open_menu, open_translate, open_translator

# How often the lock key state is checked (a few small file reads).
LOCK_POLL_MS = 50
# How often (in polls) the tray icon is matched to the "Tray icon" setting.
TRAY_SYNC_POLLS = 20
POPUP_DURATION_MS = 3000
UPDATED_POPUP_DURATION_MS = 6000

# CustomTkinter checks the system theme every 30 ms and the screen scaling every 100 ms for as
# long as a window exists. The theme is always set to dark or light here (never "system"), and
# on Linux the scaling is not detected (always 1), so check rarely: these were two thirds of the
# idle notifier's wake-ups. On Windows a DPI change (another screen) is still seen within 1 s.
ctk.AppearanceModeTracker.update_loop_interval = 60000
ctk.ScalingTracker.update_loop_interval = 1000

DARK_HEX = "#242424"
LIGHT_HEX = "#EBEBEB"
# Popup colours per theme. Light icons on the dark background and dark icons on the light one.
THEMES = {
    "dark":  {"iconPath": "light", "text": LIGHT_HEX, "bg": DARK_HEX},
    "light": {"iconPath": "dark",  "text": DARK_HEX,  "bg": LIGHT_HEX},
}


class uiCreate(ctk.CTk):
    """The notifier: shows a popup on the chosen screen(s) when a lock key changes state."""

    themePreference = "dark"

    def theme(self):
        return THEMES[self._themeName]

    def __init__(self):
        super().__init__()
        # Settings from the menu window, reloaded when the file changes.
        self.settings_watcher = app_config.SettingsWatcher()
        # Set by the OTA updater while files are being replaced.
        self.updating = False
        self._hideJob = None
        self._imageCache = {}
        self._lockWatcher = None
        self._tray = Tray()
        # "Translate" button next to selected text (off by default; see ui/selection_button.py)
        self._selection = None
        self._polls = 0
        # One popup window per selected screen; this window is the first, more are added as needed.
        self._windows = [self]
        self._keyLabels = {}

        self._themeName = self._settingsTheme()
        # Global mode, so the extra popup windows (CTkToplevel) get the same colours.
        ctk.set_appearance_mode(self._themeName)
        self.title("Toggle Keys Notifier")
        self._preparePopupWindow(self)

        updatedFrom = app_config.updated_from_version()
        if updatedFrom:
            # First start after an update: say so instead of showing the developer info.
            self._display(("updated", updatedFrom), UPDATED_POPUP_DURATION_MS)
        else:
            self._display(("splash",), POPUP_DURATION_MS)

    # ------------------------------------------------------------------ #
    # Lock key state
    # ------------------------------------------------------------------ #
    def watchLockStates(self, watcher):
        """Check the lock key state regularly (only reads it, see backend/main.py)."""
        self._lockWatcher = watcher
        self.after(LOCK_POLL_MS, self._pollLockStates)

    def _pollLockStates(self):
        try:
            for key, state in self._lockWatcher.poll():
                self.showFrame(key, state)
        except Exception as e:
            app_config.log("could not read the lock key state:", e)
        if self._handleTray():
            return  # quitting
        if self._selection is not None:
            try:
                self._selection.poll()
            except Exception as e:
                app_config.log("selection button:", e)
        self.after(LOCK_POLL_MS, self._pollLockStates)

    # ------------------------------------------------------------------ #
    # Tray icon
    # ------------------------------------------------------------------ #
    def _handleTray(self):
        """Carry out tray menu actions and follow the "Tray icon" setting. True when quitting."""
        if self._polls % TRAY_SYNC_POLLS == 0:
            wanted = bool(self.settings_watcher.get().get("tray_icon", True))
            if wanted and not self._tray.running:
                self._tray.start()
            elif not wanted and self._tray.running:
                self._tray.stop()
            self._syncSelectionButton()
            translation = bool(self.settings_watcher.get().get("translation_enabled", False))
            if translation != getattr(self, "_translationShown", None):
                self._translationShown = translation
                self._tray.refresh_menu()
        self._polls += 1
        while not self._tray.actions.empty():
            action = self._tray.actions.get_nowait()
            if action == OPEN_MENU:
                open_menu()
            elif action == TRANSLATE:
                open_translate()
            elif action == TRANSLATOR:
                open_translator(self._tray.click_point)
            elif action == QUIT:
                self.quitApp()
                return True
        return False

    def _syncSelectionButton(self):
        """Follow the "selection_button" setting (started only when switched on, and only while
        translation is turned on)."""
        settings = self.settings_watcher.get()
        wanted = bool(settings.get("translation_enabled", False) and settings.get("selection_button", False))
        running = self._selection is not None and self._selection.running
        if wanted and not running and not getattr(self, "_selectionFailed", False):
            from ui.selection_button import SelectionButton
            if self._selection is None:
                self._selection = SelectionButton(self, self.theme, open_translate)
            if not self._selection.start():
                self._selectionFailed = True  # logged; not retried every second
        elif not wanted:
            self._selectionFailed = False
            if running:
                self._selection.stop()

    def quitApp(self):
        """Quit the notifier (tray "Quit"). With the systemd service it stays stopped until the
        next login, since a clean exit is not restarted."""
        self._tray.stop()
        if self._selection is not None:
            self._selection.stop()
        self.destroy()

    def showFrame(self, key=None, state=None):
        """Show the popup for a key (Tk main thread)."""
        if self.updating or not self.settings_watcher.is_key_enabled(key):
            return
        try:
            self._display(("key", key, state), POPUP_DURATION_MS)
        except Exception as e:
            app_config.log("could not show notification:", e)
        if self.settings_watcher.get().get("play_sound"):
            sound.play(bool(state))

    # ------------------------------------------------------------------ #
    # Theme
    # ------------------------------------------------------------------ #
    def _settingsTheme(self):
        name = self.settings_watcher.get().get("theme", self.themePreference)
        return name if name in THEMES else self.themePreference

    def _applyTheme(self):
        """Switch the popups to the theme chosen in the settings, if it changed."""
        name = self._settingsTheme()
        if name == self._themeName:
            return
        self._themeName = name
        ctk.set_appearance_mode(name)
        for window in self._windows:
            window.configure(fg_color=self.theme()["bg"])
            self._clear(window)  # rebuilt with the new colours and icons

    # ------------------------------------------------------------------ #
    # Popup windows
    # ------------------------------------------------------------------ #
    def _preparePopupWindow(self, window):
        window.overrideredirect(True)
        if platform.system() == "Windows":
            # Borderless windows are not kept above other windows on Windows by default.
            window.attributes("-topmost", True)
        window.configure(fg_color=self.theme()["bg"])
        window.grid_rowconfigure((0, 1, 2), weight=1)
        window.grid_columnconfigure(0, weight=1)

    def _newPopupWindow(self):
        window = ctk.CTkToplevel(self)
        window.withdraw()
        self._preparePopupWindow(window)
        return window

    def _popupOrigins(self):
        """Top-left corner of the popup on every screen chosen in the settings (re-read every
        time, so settings changes and monitor hot-plugging are picked up)."""
        # CustomTkinter scales the window size (not its position) with the display scaling.
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        size = (round(position.POPUP_WIDTH * scaling), round(position.POPUP_HEIGHT * scaling))
        settings = self.settings_watcher.get()
        monitors = position.list_monitors()
        active = None
        if settings.get("screen_mode") == "active":
            active, _method = active_screen.detect(monitors, self)
        return position.popup_origins(settings, monitors, size, active_name=active)

    def _display(self, content, duration):
        """Show `content` on every selected screen for `duration` ms.

        content: ("splash",), ("updated", previous_version) or ("key", key_code, state).
        """
        self._applyTheme()
        origins = self._popupOrigins() or [None]
        while len(self._windows) < len(origins):
            self._windows.append(self._newPopupWindow())
        # Hide first, so the boxes are shown again on top of other windows.
        for window in self._windows:
            window.withdraw()
        for window, origin in zip(self._windows, origins):
            size = f"{position.POPUP_WIDTH}x{position.POPUP_HEIGHT}"
            window.geometry(size if origin is None else f"{size}+{origin[0]}+{origin[1]}")
            self._fill(window, content)
            window.deiconify()
            rounded.round_corners(window)
        # Restart the hide timer, so a new notification is shown for the full duration.
        if self._hideJob is not None:
            self.after_cancel(self._hideJob)
        self._hideJob = self.after(duration, self._hideAll)

    def _hideAll(self):
        self._hideJob = None
        for window in self._windows:
            window.withdraw()

    def _fill(self, window, content):
        """Build the content of one popup window (the key image label is reused)."""
        bg = self.theme()["bg"]
        if content[0] == "key":
            image = self.imageGenerator(content[1], (100, 100), state=content[2])
            label = self._keyLabels.get(window)
            if label is not None:
                label.configure(image=image)
                return
            self._clear(window)
            label = ctk.CTkLabel(window, text="", image=image, bg_color=bg)
            label.grid(padx=5, pady=5, row=0, rowspan=3, column=0, sticky="nsew")
            self._keyLabels[window] = label
            return

        self._clear(window)
        if content[0] == "updated":
            self._buildUpdatedSplash(window, content[1])
        else:
            ctk.CTkLabel(window, text="", image=self.imageGenerator("default", (70, 70), state=None), bg_color=bg
                         ).grid(padx=5, pady=5, row=0, column=0, sticky="ew")
            ctk.CTkLabel(window, text=f"Developed\nby Muhammet Sarican\nversion: {app_config.get_version()}",
                         font=("Consolas", 10), bg_color=bg, text_color=self.theme()["text"]
                         ).grid(padx=5, pady=5, row=1, rowspan=2, column=0, sticky="ew")

    def _clear(self, window):
        for child in window.winfo_children():
            # The extra popup windows are children of the main one; keep them.
            if not isinstance(child, tkinter.Toplevel):
                child.destroy()
        self._keyLabels.pop(window, None)

    def _buildUpdatedSplash(self, window, previousVersion):
        """Update icon, "Updated! 👍🫰" and the old → new version."""
        bg, text = self.theme()["bg"], self.theme()["text"]
        icon = os.path.join(app_config.APP_DIR, "icons", "final", self.theme()["iconPath"], "update.png")
        try:
            image = ctk.CTkImage(dark_image=Image.open(icon), size=(50, 50))
            ctk.CTkLabel(window, text="", image=image, bg_color=bg).grid(row=0, column=0, pady=(8, 0))
        except OSError:
            pass

        line = ctk.CTkFrame(window, fg_color=bg)
        line.grid(row=1, column=0)
        ctk.CTkLabel(line, text="Updated!", font=("Consolas", 13, "bold"), bg_color=bg, text_color=text
                     ).grid(row=0, column=0, padx=(0, 5))
        thumbs = os.path.join(app_config.APP_DIR, "icons", "final", "thumbs.png")
        try:
            image = Image.open(thumbs)
            height = 20
            emoji = ctk.CTkImage(dark_image=image, size=(round(image.width * height / image.height), height))
            ctk.CTkLabel(line, text="", image=emoji, bg_color=bg).grid(row=0, column=1)
        except OSError:
            pass

        ctk.CTkLabel(window, text=f"{previousVersion} → {app_config.get_version()}", font=("Consolas", 11),
                     bg_color=bg, text_color=text).grid(row=2, column=0, pady=(0, 8))

    # Image generator uses for getting image from storage
    def imageGenerator(self, key, size, state):
        cacheKey = (self.theme()["iconPath"], key, size, state)
        if cacheKey in self._imageCache:
            return self._imageCache[cacheKey]
        path = os.path.join(app_config.APP_DIR, "icons", "final", self.theme()["iconPath"], "")
        if state is not None:
            if state:
                path+="open/"
            else:
                path+="close/"
        if key=="CL":
            path+="caps-lock-finally.png"
        elif key=="NL":
            path+="num-lock-finally.png"
        elif key=="SL":
            path+="scroll-lock-finally.png"
        else:
            path+="default.png"
        image = ctk.CTkImage(
            dark_image=Image.open(path),
            size=size,
        )
        self._imageCache[cacheKey] = image
        return image

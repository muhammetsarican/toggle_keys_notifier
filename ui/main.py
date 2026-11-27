import customtkinter as ctk, ctypes
import tkinter
from PIL import Image
import glob
import queue
import os
import time
import app_config
from ui import active_screen, position

# How long to wait for a lock key's state to change after it is pressed / released.
PRESS_TOGGLE_TIMEOUT = 0.05
RELEASE_TOGGLE_TIMEOUT = 0.15
# How often the remembered lock states are re-synced with the system (e.g. changed by another app).
LOCK_SYNC_MS = 1000
# A key press without a release after this long is forgotten (its release event was missed).
PENDING_EXPIRY = 10.0
POPUP_DURATION_MS = 3000
UPDATED_POPUP_DURATION_MS = 6000

class uiCreate(ctk.CTk):
    # __init__ method create an ui and at first it shows developer info
    keysFirstState={
        "capslock":False,
        "numlock":False,
        "scrolllock":False
    }

    dark_hex="#242424"
    light_hex="#EBEBEB"

    themePreference="dark"

    def theme(self):
        if self.themePreference =="dark":
            return {
                "iconPath":"light",
                "text":self.light_hex,
                "bg":self.dark_hex
            }
        else:
            return {
                "iconPath":"dark",
                "text":self.dark_hex,
                "bg":self.light_hex
            }

    def __init__(self):
        super().__init__()
        # Per-key notification toggles from the settings window, reloaded when the file changes.
        self.settings_watcher = app_config.SettingsWatcher()
        # Set by the OTA updater while files are being replaced.
        self.updating = False
        # showFrame is called from the keyboard thread; Tk may only be used from the main thread,
        # so requests are queued here and handled by _processEvents on the main thread.
        self._events = queue.Queue()
        self._hideJob = None
        self._imageCache = {}
        # One popup window per selected screen; this window is the first, more are added as needed.
        self._windows = [self]
        self._keyLabels = {}
        # Lock keys being pressed: {name: (state snapshot, state shown on press or None, time)}.
        self._pendingLocks = {}

        # Instance copy, so the class-level defaults are not shared/mutated. The last known state
        # of each lock key (kept in sync with the system by _syncLockStates).
        self.keysFirstState = dict(self.keysFirstState)
        for key in self.keysFirstState.keys():
            self.keysFirstState[key] = bool(self.readLedState(key))

        # Global mode, so the extra popup windows (CTkToplevel) get the same colours.
        ctk.set_appearance_mode(self.themePreference)
        self.title("Toggle Keys Notifier")
        self._preparePopupWindow(self)

        updatedFrom = app_config.pop_updated_from()
        if updatedFrom:
            # First start after an update: say so instead of showing the developer info.
            self._display(("updated", updatedFrom), UPDATED_POPUP_DURATION_MS)
        else:
            self._display(("splash",), POPUP_DURATION_MS)
        self.after(50, self._processEvents)
        self.after(LOCK_SYNC_MS, self._syncLockStates)

    # ------------------------------------------------------------------ #
    # Popup windows
    # ------------------------------------------------------------------ #
    def _preparePopupWindow(self, window):
        window.overrideredirect(True)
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

    def showFrame(self, key=None, state=None):
        """Show the popup for a key. Safe to call from any thread."""
        if self.updating or not self.settings_watcher.is_key_enabled(key):
            return
        self._events.put((key, state))

    def _processEvents(self):
        try:
            while True:
                key, state = self._events.get_nowait()
                self._display(("key", key, state), POPUP_DURATION_MS)
        except queue.Empty:
            pass
        except Exception as e:
            app_config.log("could not show notification:", e)
        self.after(50, self._processEvents)

    # Image generator uses for getting image from storage
    def imageGenerator(self, key, size, state):
        cacheKey = (self.theme()["iconPath"], key, size, state)
        if cacheKey in self._imageCache:
            return self._imageCache[cacheKey]
        SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
        path = os.path.join(SCRIPT_DIR,"../", "icons", "final",self.theme()["iconPath"],"")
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

    # ------------------------------------------------------------------ #
    # Lock key state
    #
    # The state is read from the system (keyboard LEDs on Linux, the toggle
    # bit on Windows) instead of being remembered and flipped: flipping drifts
    # (missed presses, auto-repeat, duplicate devices).
    #
    # Timing matters: with XKB (X11 and Wayland) a lock key is switched ON when
    # it is pressed, but switched OFF only when it is released. So the state is
    # decided on press if it changes right away, otherwise on release.
    # ------------------------------------------------------------------ #
    @staticmethod
    def readLeds(key_name):
        """{led path: on?} for every keyboard LED of this lock key."""
        leds = {}
        for path in glob.glob(f"/sys/class/leds/*::{key_name}/brightness"):
            try:
                with open(path) as f:
                    leds[path] = f.read().strip() not in ("", "0")
            except OSError:
                continue
        return leds

    @staticmethod
    def _majority(values):
        values = list(values)
        return sum(values) * 2 >= len(values) if values else None

    @classmethod
    def readLedState(cls, key_name):
        """Lock state from the keyboard LEDs (majority of devices), or None if there is no LED."""
        return cls._majority(cls.readLeds(key_name).values())

    def _readLockState(self, keyState, osName):
        """{source: on?}: one entry per keyboard LED on Linux, the toggle bit on Windows."""
        if osName == "Linux":
            return self.readLeds(keyState["name"])
        if osName == "Windows":
            # Low bit of GetKeyState = toggle state (the return value is a signed SHORT).
            return {"GetKeyState": bool(ctypes.WinDLL("User32.dll").GetKeyState(keyState["code"]) & 1)}
        return {}

    def _waitForToggle(self, keyState, osName, before, timeout):
        """The new state if the lock state changes from `before` within `timeout`, else None.
        Only sources that changed are counted, so a device whose LED is not driven (or lags
        behind) cannot outvote the ones that actually toggled."""
        deadline = time.monotonic() + timeout
        while True:
            now = self._readLockState(keyState, osName)
            changed = [on for source, on in now.items() if source in before and before[source] != on]
            if changed:
                return self._majority(changed)
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.005)

    def lockKeyPressed(self, keyState, osName):
        """Lock key pressed. Returns the new state if it is already known (key switched on),
        or None: then lockKeyReleased decides once the key is released (key switched off)."""
        name = keyState["name"]
        before = self._readLockState(keyState, osName)
        if not before:
            # The state cannot be read (no LED for this key): fall back to flipping it.
            self._pendingLocks.pop(name, None)
            self.keysFirstState[name] = not self.keysFirstState[name]
            return self.keysFirstState[name]
        current = self._majority(before.values())
        if current != self.keysFirstState[name]:
            # The system switched it before this event arrived: that is the new state.
            state = current
        else:
            state = self._waitForToggle(keyState, osName, before, PRESS_TOGGLE_TIMEOUT)
        if state is None:
            # Not switched yet: it is being switched off, which happens on release.
            self._pendingLocks[name] = (before, None, time.monotonic())
            return None
        self.keysFirstState[name] = state
        # Checked again on release, in case it still changes (then the shown state was wrong).
        self._pendingLocks[name] = (self._readLockState(keyState, osName), state, time.monotonic())
        return state

    def lockKeyReleased(self, keyState, osName):
        """Lock key released. Returns the new state if it was not shown yet (decided on release,
        or different from what was shown on press), else None."""
        name = keyState["name"]
        pending = self._pendingLocks.pop(name, None)
        if pending is None:
            return None
        snapshot, shown, _pressed_at = pending
        state = self._waitForToggle(keyState, osName, snapshot, RELEASE_TOGGLE_TIMEOUT)
        if state is None:
            if shown is not None:
                return None  # nothing changed since the press: the shown state is right
            # Nothing changed since the press: it had already changed before the press was
            # seen, so the current state is the new one.
            state = self._majority(self._readLockState(keyState, osName).values())
        self.keysFirstState[name] = state
        return state if state != shown else None

    def _syncLockStates(self):
        """Keep the remembered states in line with the system (Tk main thread, once a second)."""
        now = time.monotonic()
        for name in list(self.keysFirstState):
            pending = self._pendingLocks.get(name)
            if pending is not None and now - pending[2] < PENDING_EXPIRY:
                continue  # key is being pressed: lockKeyReleased will update it
            self._pendingLocks.pop(name, None)  # release event was missed
            led = self.readLedState(name)
            if led is not None:
                self.keysFirstState[name] = led
        self.after(LOCK_SYNC_MS, self._syncLockStates)

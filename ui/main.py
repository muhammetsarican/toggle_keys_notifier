import customtkinter as ctk, ctypes
from PIL import Image
import glob
import queue
import os
import time
import app_config
from ui import position

# How long to wait for the lock state to change after a key press.
STATE_CHANGE_TIMEOUT = 0.2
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
        self._keyLabel = None
        self._hideJob = None
        self._imageCache = {}

        # Instance copy, so the class-level defaults are not shared/mutated. Only used as a
        # fallback for keys whose state cannot be read from the system.
        self.keysFirstState = dict(self.keysFirstState)
        for key in self.keysFirstState.keys():
            self.keysFirstState[key] = bool(self.readLedState(key))

        self._placePopup()
        self.overrideredirect(True)

        self.title("Toggle Keys Notifier")

        self._set_appearance_mode(self.themePreference)

        self.grid_rowconfigure((0, 1), weight=1)
        self.grid_columnconfigure((0), weight=1)

        updatedFrom = app_config.pop_updated_from()
        if updatedFrom:
            # First start after an update: say so instead of showing the developer info.
            self._buildUpdatedSplash(updatedFrom)
            duration = UPDATED_POPUP_DURATION_MS
        else:
            ctk.CTkLabel(self, text="",
                        image=self.imageGenerator("default", (70, 70), state=None), bg_color=(self.theme()["bg"])
                        ).grid(padx=5, pady=5, row=0, column=0, sticky="ew")

            ctk.CTkLabel(self, text=f"Developed\nby Muhammet Sarican\nversion: {app_config.get_version()}",font=("Consolas", 10), bg_color=(self.theme()["bg"]), text_color=(self.theme()["text"])
                        ).grid(padx=5, pady=5, row=1, column=0, sticky="ew")
            duration = POPUP_DURATION_MS

        self._hideJob = self.after(duration, self.withdraw)
        self.after(50, self._processEvents)

    def _buildUpdatedSplash(self, previousVersion):
        path = os.path.join(app_config.APP_DIR, "icons", "final", "updated.png")
        try:
            image = Image.open(path)
            height = 52
            emoji = ctk.CTkImage(dark_image=image, size=(round(image.width * height / image.height), height))
            ctk.CTkLabel(self, text="", image=emoji, bg_color=(self.theme()["bg"])
                         ).grid(padx=5, pady=(10, 0), row=0, column=0, sticky="ew")
        except OSError:
            pass
        ctk.CTkLabel(self, text=f"Updated!\n{previousVersion} → {app_config.get_version()}",
                     font=("Consolas", 12, "bold"), bg_color=(self.theme()["bg"]), text_color=(self.theme()["text"])
                     ).grid(padx=5, pady=(0, 8), row=1, column=0, sticky="ew")

    def showFrame(self, key=None, state=None):
        """Show the popup for a key. Safe to call from any thread."""
        if self.updating or not self.settings_watcher.is_key_enabled(key):
            return
        self._events.put((key, state))

    def _processEvents(self):
        try:
            while True:
                key, state = self._events.get_nowait()
                self._show(key, state)
        except queue.Empty:
            pass
        except Exception as e:
            app_config.log("could not show notification:", e)
        self.after(50, self._processEvents)

    def _placePopup(self):
        """Move the popup to the monitor/position chosen in the settings (re-read every time,
        so settings changes and monitor hot-plugging are picked up)."""
        # CustomTkinter scales the window size (not its position) with the display scaling.
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        size = (round(position.POPUP_WIDTH * scaling), round(position.POPUP_HEIGHT * scaling))
        origin = position.popup_origin(self.settings_watcher.get(), popup_size=size)
        if origin is None:
            self.geometry(f"{position.POPUP_WIDTH}x{position.POPUP_HEIGHT}")
            return
        self.geometry(f"{position.POPUP_WIDTH}x{position.POPUP_HEIGHT}+{origin[0]}+{origin[1]}")

    def _show(self, key, state):
        image = self.imageGenerator(key, (100, 100), state=state)
        # Hide first, so the box is shown again on top of other windows.
        self.withdraw()
        self._placePopup()
        if self._keyLabel is None:
            # First notification: replace the start-up info with a single, reused image label.
            for child in self.winfo_children():
                child.destroy()
            self._keyLabel = ctk.CTkLabel(self, text="", image=image, bg_color=(self.theme()["bg"]))
            self._keyLabel.grid(padx=5, pady=5, rowspan=2, row=0, column=0, sticky="nsew")
        else:
            self._keyLabel.configure(image=image)
        self.deiconify()
        # Restart the hide timer, so a new notification is shown for the full duration.
        if self._hideJob is not None:
            self.after_cancel(self._hideJob)
        self._hideJob = self.after(POPUP_DURATION_MS, self.withdraw)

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
    # The state is read from the system after every press instead of being
    # remembered and flipped: flipping drifts (missed presses, auto-repeat,
    # duplicate devices) and then shows the opposite state forever.
    # ------------------------------------------------------------------ #
    @staticmethod
    def _waitForChange(read):
        """Return the lock state after a key press.

        When the key event arrives the system usually still reports the *old* state, so wait
        until it changes. If it does not change in time, the state had already been updated
        before the first read, so the current value is the right one.
        """
        before = read()
        deadline = time.monotonic() + STATE_CHANGE_TIMEOUT
        while True:
            time.sleep(0.01)
            current = read()
            if current != before or time.monotonic() >= deadline:
                return current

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

    def LinuxKeyState(self, key_name):
        before = self.readLeds(key_name)
        if not before:
            # No LED exposed for this key: fall back to flipping the remembered state.
            self.keysFirstState[key_name] = not self.keysFirstState[key_name]
            return self.keysFirstState[key_name]

        deadline = time.monotonic() + STATE_CHANGE_TIMEOUT
        while True:
            time.sleep(0.01)
            now = self.readLeds(key_name)
            # Trust the LEDs that toggled since the press: a device whose LED is not driven
            # (or lags behind) cannot outvote the ones that actually changed.
            changed = [on for path, on in now.items() if path in before and before[path] != on]
            if changed:
                state = self._majority(changed)
                break
            if time.monotonic() >= deadline:
                # Nothing toggled: the LEDs were already updated before the first read.
                state = self._majority(now.values() or before.values())
                break
        self.keysFirstState[key_name] = state
        return state

    def WindowsKeyState(self, code):
        user32 = ctypes.WinDLL("User32.dll")
        # Low bit of GetKeyState = toggle state (the return value is a signed SHORT).
        return self._waitForChange(lambda: bool(user32.GetKeyState(code) & 1))

    def is_capslock_on(self, keyState, os):
        if os=="Linux":
            return self.LinuxKeyState(keyState["name"])
        if os=="Windows":
            return self.WindowsKeyState(keyState["code"])
        return None

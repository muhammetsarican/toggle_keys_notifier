import platform

# Lock keys: keyboard-library key name, Linux evdev scan code, setting/LED name, Windows virtual-key code, UI code.
LOCK_KEYS = (
    {"event_name": "caps lock",   "scan_code": 58, "name": "capslock",   "code": 0x14, "ui": "CL"},
    {"event_name": "num lock",    "scan_code": 69, "name": "numlock",    "code": 0x90, "ui": "NL"},
    {"event_name": "scroll lock", "scan_code": 70, "name": "scrolllock", "code": 0x91, "ui": "SL"},
)


class KeyboardEvent:
    os_name = platform.system()

    def _match(self, event):
        name = (event.name or "").lower()
        for key in LOCK_KEYS:
            if name == key["event_name"]:
                return key
        # Key names come from the keymap and can differ between layouts/locales; on Linux the
        # evdev scan codes of the lock keys are fixed, so use them as a fallback.
        if self.os_name == "Linux":
            for key in LOCK_KEYS:
                if event.scan_code == key["scan_code"]:
                    return key
        return None

    def on_key_press(self, event, root=None):
        if root is None:
            return
        key = self._match(event)
        if key is not None:
            root.showFrame(key["ui"], root.is_capslock_on(key, self.os_name))

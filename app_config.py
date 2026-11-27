"""Shared paths, version and user settings for Toggle Keys Notifier.

The notifier runs as root (via sudo) on Linux, while the settings window runs as
the normal desktop user, so the settings file always lives in the *desktop
user's* config directory (resolved through $SUDO_USER when running as root).
"""
import copy
import json
import os
import platform
import re
import sys
import tempfile

APP_DIR = os.path.dirname(os.path.abspath(__file__))
APP_NAME = "Toggle Keys Notifier"
AUTHOR = "Muhammet Sarican"
REPO_URL = "https://github.com/muhammetsarican/toggle_keys_notifier"
FEEDBACK_EMAIL = "muhammetsarican.info@gmail.com"
LICENSE = "MIT"
VERSION_FILE = os.path.join(APP_DIR, "VERSION")
INSTALL_CONF = os.path.join(APP_DIR, "install.conf")
# Written by install.sh when it replaces an older version; holds that old version.
UPDATED_FROM_FILE = os.path.join(APP_DIR, ".updated_from")

# Notification toggles: setting name -> key code used by the UI/backend.
KEYS = {
    "capslock": "CL",
    "numlock": "NL",
    "scrolllock": "SL",
}
KEY_LABELS = {
    "capslock": "Caps Lock",
    "numlock": "Num Lock",
    "scrolllock": "Scroll Lock",
}
SCREEN_MODES = ("selected", "active")
DEFAULT_SETTINGS = {
    "capslock": True,
    "numlock": True,
    "scrolllock": True,
    # Not shown in the settings window; set to false in settings.json to disable OTA updates.
    "auto_update": True,
    # Popup placement (see ui/position.py): monitors to show it on, "" = primary monitor.
    "monitors": [""],
    # "selected" = on the monitors above, "active" = only on the screen the user works on.
    "screen_mode": "selected",
    # False = default bottom-centre placement; True = use position_x/position_y.
    "custom_position": False,
    # Offset of the popup centre from the monitor centre, in pixels (x right, y down).
    "position_x": 0,
    "position_y": 0,
    # Pin the axis to the monitor centre.
    "lock_x": False,
    "lock_y": False,
}


def get_version():
    try:
        with open(VERSION_FILE) as f:
            return f.read().strip() or "0.0.0"
    except OSError:
        return "0.0.0"


def pop_updated_from():
    """The version this install was just updated from (and forget it), or None."""
    try:
        with open(UPDATED_FROM_FILE) as f:
            previous = f.read().strip()
    except OSError:
        return None
    try:
        os.remove(UPDATED_FROM_FILE)
    except OSError:
        pass
    return previous if re.fullmatch(r"\d+(\.\d+){0,3}", previous) else None


def _user_home():
    """Home directory of the desktop user, even when running as root through sudo."""
    sudo_user = os.environ.get("SUDO_USER")
    if platform.system() == "Linux" and os.geteuid() == 0 and sudo_user and sudo_user != "root":
        import pwd
        try:
            return pwd.getpwnam(sudo_user).pw_dir
        except KeyError:
            pass
    return os.path.expanduser("~")


def settings_path():
    if platform.system() == "Windows":
        base = os.environ.get("APPDATA") or os.path.join(_user_home(), "AppData", "Roaming")
    else:
        # Always ~/.config (not $XDG_CONFIG_HOME): the root notifier cannot see the user's
        # environment, so both processes must agree on a fixed location.
        base = os.path.join(_user_home(), ".config")
    return os.path.join(base, "toggle_keys_notifier", "settings.json")


def load_settings():
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    try:
        with open(settings_path()) as f:
            data = json.load(f)
        if isinstance(data, dict):
            # 1.2.0 stored a single "monitor"; carry it over to the "monitors" list.
            if "monitors" not in data and isinstance(data.get("monitor"), str):
                data["monitors"] = [data["monitor"]]
            for key, default in DEFAULT_SETTINGS.items():
                value = data.get(key)
                # Exact type match, so e.g. true is not accepted as a number.
                if type(value) is not type(default):
                    continue
                if isinstance(value, list):
                    value = [v for v in value if isinstance(v, str)] or list(default)
                if key == "screen_mode" and value not in SCREEN_MODES:
                    continue
                settings[key] = value
    except (OSError, ValueError):
        pass
    return settings


def save_settings(settings):
    """Atomically write the settings file (called by the settings window as the desktop user)."""
    path = settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {key: settings.get(key, default) for key, default in DEFAULT_SETTINGS.items()}
    data["monitors"] = list(dict.fromkeys(data["monitors"])) or [""]  # no duplicates, never empty
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".settings-", suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class SettingsWatcher:
    """Cheap, cached access to the settings file; reloads only when it changes on disk."""

    def __init__(self):
        self._mtime = None
        self._settings = copy.deepcopy(DEFAULT_SETTINGS)

    def get(self):
        try:
            mtime = os.stat(settings_path()).st_mtime_ns
        except OSError:
            mtime = None
        if mtime != self._mtime:
            self._mtime = mtime
            self._settings = load_settings()
        return self._settings

    def is_key_enabled(self, key_code):
        settings = self.get()
        for name, code in KEYS.items():
            if code == key_code:
                return settings.get(name, True)
        return True


def log(*args):
    print("[toggle_keys_notifier]", *args, file=sys.stderr, flush=True)

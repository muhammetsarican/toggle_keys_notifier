"""Shared paths, version and user settings for Toggle Keys Notifier.

The notifier and the menu run as the normal desktop user. (Versions before 1.5.0
ran the notifier as root via sudo; when that happens, files are still read from
and written to the *desktop user's* config directory, resolved through $SUDO_USER.)
"""
import copy
import json
import os
import platform
import re
import sys
import tempfile

# A Windows .exe built with PyInstaller unpacks its files (icons, sounds, VERSION) into
# sys._MEIPASS; otherwise they are next to this file.
IS_FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = getattr(sys, "_MEIPASS", None) if IS_FROZEN else None
APP_DIR = APP_DIR or os.path.dirname(os.path.abspath(__file__))
APP_NAME = "Toggle Keys Notifier"
AUTHOR = "Muhammet Sarican"
REPO_URL = "https://github.com/muhammetsarican/toggle_keys_notifier"
WEBSITE_URL = "https://togglekeys.freehour.dev"
# Website page about the translators' free limits and MyMemory's email option (linked from the menu).
TRANSLATION_HELP_URL = WEBSITE_URL + "/translation-limits.html"
# Website section about offline translation (linked from the menu).
OFFLINE_HELP_URL = TRANSLATION_HELP_URL + "#offline"
# MyMemory has no sign-up page of its own: its "Log in" box sends new users to a Translated account.
MYMEMORY_SIGNUP_URL = "https://translated.com/top/sign-up?ref=mm"
FEEDBACK_EMAIL = "muhammetsarican@gmail.com"
LICENSE = "MIT"
# Names of the Windows programs (made by build_windows.ps1).
WINDOWS_NOTIFIER_EXE = "Toggle Keys Notifier.exe"
WINDOWS_MENU_EXE = "Toggle Keys Notifier Menu.exe"
WINDOWS_TRANSLATE_EXE = "Toggle Keys Notifier Translate.exe"
VERSION_FILE = os.path.join(APP_DIR, "VERSION")
INSTALL_CONF = os.path.join(APP_DIR, "install.conf")
# Written by install.sh when it replaces an older version; holds that old version.
UPDATED_FROM_FILE = os.path.join(APP_DIR, ".updated_from")
VERSION_PATTERN = r"\d+(\.\d+){0,3}"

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
THEMES = ("dark", "light")
BUTTON_STYLES = ("icon_text", "icon")
TRANSLATION_ENGINES = ("online", "offline")
DEFAULT_SETTINGS = {
    "capslock": True,
    "numlock": True,
    "scrolllock": True,
    # Colours of the popup and the menu: "dark" or "light".
    "theme": "dark",
    # Play a short sound (sounds/on.wav or off.wav) when a lock key changes state.
    "play_sound": False,
    # Show the notifier's tray icon (with "Open menu" and "Quit").
    "tray_icon": True,
    # Translate selection (translate.py, the Translate button, the tray item): off by default.
    # While off, nothing is translated or sent anywhere.
    "translation_enabled": False,
    # Translate selection (translate.py): target language, and the language used instead when
    # the text is already in the target language (codes from translator.LANGUAGES).
    "translate_to": "en",
    "translate_alt": "tr",
    # "online" (Google Translate, MyMemory) or "offline" (models downloaded from the menu that
    # run on this computer; see offline_translator.py).
    "translation_engine": "online",
    # Email address sent to MyMemory (the fallback translator) for its higher free limit:
    # 50,000 instead of 5,000 characters a day. No account needed; "" = none.
    "mymemory_email": "",
    # Show a "Translate" button next to the mouse pointer when text is selected (copied on Windows).
    "selection_button": False,
    # What the Translate button shows: "icon_text" (文A icon + "Translate · 40/500") or "icon".
    "selection_button_style": "icon_text",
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


def _version_tuple(value):
    return tuple(int(part) for part in re.findall(r"\d+", value))


def load_state():
    """state.json: app state that is not a setting (shared by the app's processes)."""
    return _load_json(state_path())


def update_state(**changes):
    """Change values in state.json (None removes a value)."""
    state = load_state()
    for key, value in changes.items():
        if value is None:
            state.pop(key, None)
        else:
            state[key] = value
    try:
        _write_json(state_path(), state)
    except OSError as e:
        log("could not save state:", e)


def updated_from_version():
    """The version this install was updated from, on the first start of a newer version;
    otherwise None. The last version that ran is remembered in state.json."""
    current = get_version()
    state = _load_json(state_path())
    previous = state.get("last_version") if isinstance(state.get("last_version"), str) else None
    if previous is None:
        # First start with state.json: fall back to the marker install.sh leaves on an update.
        try:
            with open(UPDATED_FROM_FILE) as f:
                previous = f.read().strip() or None
        except OSError:
            pass
    if previous != current:
        try:
            _write_json(state_path(), dict(state, last_version=current))
        except OSError as e:
            log("could not save state:", e)
    if previous and re.fullmatch(VERSION_PATTERN, previous) \
            and _version_tuple(previous) < _version_tuple(current):
        return previous
    return None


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


def config_dir():
    if platform.system() == "Windows":
        base = os.environ.get("APPDATA") or os.path.join(_user_home(), "AppData", "Roaming")
    else:
        # Always ~/.config (not $XDG_CONFIG_HOME), so every process agrees on one location
        # (a process started through sudo does not see the user's environment).
        base = os.path.join(_user_home(), ".config")
    return os.path.join(base, "toggle_keys_notifier")


def settings_path():
    return os.path.join(config_dir(), "settings.json")


def state_path():
    """App state that is not a setting (e.g. the last version that ran)."""
    return os.path.join(config_dir(), "state.json")


def _load_json(path):
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path, data):
    """Atomically write a JSON file in the config directory."""
    directory = os.path.dirname(path)
    created = not os.path.isdir(directory)
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".tmp-", suffix=".json")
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
    # Written by a root process (started through sudo): give the files to the desktop user,
    # so the user's own processes can still change them.
    if platform.system() == "Linux" and os.geteuid() == 0 and os.environ.get("SUDO_UID", "").isdigit():
        uid = int(os.environ["SUDO_UID"])
        gid = int(os.environ.get("SUDO_GID", uid)) if os.environ.get("SUDO_GID", "").isdigit() else uid
        for target in ([directory] if created else []) + [path]:
            try:
                os.chown(target, uid, gid)
            except OSError:
                pass


def load_settings():
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    try:
        with open(settings_path()) as f:
            data = json.load(f)
        if isinstance(data, dict):
            # 1.2.0 stored a single "monitor"; carry it over to the "monitors" list.
            if "monitors" not in data and isinstance(data.get("monitor"), str):
                data["monitors"] = [data["monitor"]]
            # Before 1.10.0's switch, turning on the Translate button meant using translation.
            if "translation_enabled" not in data and data.get("selection_button") is True:
                data["translation_enabled"] = True
            for key, default in DEFAULT_SETTINGS.items():
                value = data.get(key)
                # Exact type match, so e.g. true is not accepted as a number.
                if type(value) is not type(default):
                    continue
                if isinstance(value, list):
                    value = [v for v in value if isinstance(v, str)] or list(default)
                if (key == "screen_mode" and value not in SCREEN_MODES) or (key == "theme" and value not in THEMES) \
                        or (key == "selection_button_style" and value not in BUTTON_STYLES) \
                        or (key == "translation_engine" and value not in TRANSLATION_ENGINES):
                    continue
                settings[key] = value
    except (OSError, ValueError):
        pass
    return settings


def save_settings(settings):
    """Atomically write the settings file."""
    data = {key: settings.get(key, default) for key, default in DEFAULT_SETTINGS.items()}
    data["monitors"] = list(dict.fromkeys(data["monitors"])) or [""]  # no duplicates, never empty
    _write_json(settings_path(), data)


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
    message = " ".join(str(a) for a in ("[toggle_keys_notifier]",) + args)
    if sys.stderr is not None:
        print(message, file=sys.stderr, flush=True)
        return
    # Windowed .exe: there is no console, so write to a log file in the config directory.
    try:
        os.makedirs(config_dir(), exist_ok=True)
        with open(os.path.join(config_dir(), "log.txt"), "a", encoding="utf-8") as f:
            f.write(message + "\n")
    except OSError:
        pass

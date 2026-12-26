"""A desktop keyboard shortcut that opens the translator window (translate.py --window).

The app never reads key presses: the shortcut is registered with the desktop's own shortcut
system, which starts the translator when it is pressed.

- KDE Plasma: kglobalaccel over D-Bus, for a launcher file in ~/.local/share/applications
  (LAUNCHER_FILE). It shows up in System Settings → Keyboard → Shortcuts, where it can be
  changed or removed too.
- GNOME: a custom shortcut (org.gnome.settings-daemon.plugins.media-keys, with gsettings), as
  in Settings → Keyboard → Custom Shortcuts.
- Windows: a Start menu shortcut with a hotkey. Windows only allows hotkeys with Ctrl and/or Alt
  (Shift can be added), and no Windows key.
- Elsewhere it is not available; the menu shows the command to add as a custom shortcut.

`python system_shortcut.py --remove` removes it wherever it was set (install.sh --uninstall).

Shortcuts are written like "Meta+Shift+T": modifiers Ctrl, Alt, Shift and Meta (the Windows /
Super key), then one key: A-Z, 0-9, F1-F12 or Space.
"""
import ast
import os
import platform
import re
import shutil
import subprocess

import app_config

LAUNCHER_FILE = "toggle-keys-notifier-translator.desktop"
NAME = "Toggle Keys Notifier: Translator"
# KDE
KDE_ACTION = [LAUNCHER_FILE, "_launch", NAME, NAME]
KDE_COMPONENT_PATH = "/component/" + re.sub(r"[^A-Za-z0-9]", "_", LAUNCHER_FILE)
QT_MODIFIERS = {"Shift": 0x02000000, "Ctrl": 0x04000000, "Alt": 0x08000000, "Meta": 0x10000000}
QT_KEY_MASK = 0x01FFFFFF
QT_F1 = 0x01000030
# kglobalaccel flags. Without SET_PRESENT the shortcut is saved but not "present", so KDE
# ignores the key press (the component is inactive) until the next login.
SET_PRESENT = 2
NO_AUTOLOADING = 4   # set these keys, not the ones saved before
# GNOME
GNOME_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
GNOME_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/toggle-keys-notifier-translator/"
GNOME_MODIFIERS = {"Ctrl": "<Primary>", "Alt": "<Alt>", "Shift": "<Shift>", "Meta": "<Super>"}
# Windows
WINDOWS_LINK = "Toggle Keys Notifier Translator.lnk"
TIMEOUT = 10
MODIFIER_ORDER = ("Meta", "Ctrl", "Alt", "Shift")   # as KDE writes them


class ShortcutError(Exception):
    pass


# --------------------------------------------------------------------------- #
# Shortcut text
# --------------------------------------------------------------------------- #
def parse(text):
    """"Meta+Shift+T" -> ({"Meta", "Shift"}, "T"). Raises ShortcutError."""
    parts = [p.strip() for p in (text or "").split("+") if p.strip()]
    if not parts:
        raise ShortcutError("No shortcut.")
    aliases = {"control": "Ctrl", "super": "Meta", "win": "Meta", "windows": "Meta"}
    modifiers = {aliases.get(p.lower(), p.capitalize()) for p in parts[:-1]}
    key = parts[-1]
    if not modifiers <= set(QT_MODIFIERS):
        raise ShortcutError(f"Unknown modifier in {text}.")
    key = key.upper() if len(key) == 1 else key.capitalize() if key.lower() == "space" else key.upper()
    if not (re.fullmatch(r"[A-Z0-9]", key) or re.fullmatch(r"F([1-9]|1[0-2])", key) or key == "Space"):
        raise ShortcutError(f"{parts[-1]} can't be used; use a letter, a digit, F1-F12 or Space.")
    if not modifiers and not key.startswith("F"):
        raise ShortcutError("Add Ctrl, Alt, Shift or Meta (only F1-F12 work alone).")
    return modifiers, key


def format_shortcut(modifiers, key):
    return "+".join([m for m in MODIFIER_ORDER if m in modifiers] + [key])


def _qt_key(text):
    modifiers, key = parse(text)
    code = QT_F1 + int(key[1:]) - 1 if re.fullmatch(r"F\d+", key) else 0x20 if key == "Space" else ord(key)
    for name in modifiers:
        code |= QT_MODIFIERS[name]
    return code


def _from_qt_key(code):
    modifiers = {name for name, mask in QT_MODIFIERS.items() if code & mask}
    key = code & QT_KEY_MASK
    if QT_F1 <= key < QT_F1 + 12:
        name = f"F{key - QT_F1 + 1}"
    elif key == 0x20:
        name = "Space"
    elif 0x30 <= key <= 0x5A:
        name = chr(key)
    else:
        return ""
    return format_shortcut(modifiers, name)


def _gnome_binding(text):
    modifiers, key = parse(text)
    name = key.lower() if len(key) == 1 else "space" if key == "Space" else key
    return "".join(GNOME_MODIFIERS[m] for m in MODIFIER_ORDER if m in modifiers) + name


def _from_gnome_binding(binding):
    modifiers = {name for name, tag in GNOME_MODIFIERS.items() if tag in binding}
    if "<Control>" in binding or "<Ctrl>" in binding:
        modifiers.add("Ctrl")
    key = re.sub(r"<[^>]+>", "", binding)
    try:
        return format_shortcut(*parse(format_shortcut(modifiers, key)))
    except ShortcutError:
        return ""


# --------------------------------------------------------------------------- #
# Which desktop
# --------------------------------------------------------------------------- #
def desktop():
    """"kde", "gnome", "windows", or None (not supported here)."""
    if platform.system() == "Windows":
        return "windows"
    if platform.system() != "Linux":
        return None
    current = os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
    if "KDE" in current:
        return "kde" if _kglobalaccel() is not None else None
    if "GNOME" in current and shutil.which("gsettings"):
        return "gnome"
    return None


def is_available():
    return desktop() is not None


def translator_command():
    """The command the shortcut runs."""
    from ui import tray
    return tray.translate_command() + ["--window"]


def manual_command():
    return " ".join(f'"{part}"' if " " in part else part for part in translator_command())


# --------------------------------------------------------------------------- #
# KDE
# --------------------------------------------------------------------------- #
def _kglobalaccel():
    try:
        from gi.repository import Gio
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("org.kde.kglobalaccel", "/kglobalaccel", "org.freedesktop.DBus.Peer", "Ping",
                      None, None, Gio.DBusCallFlags.NONE, 2000, None)
        return bus
    except Exception:
        return None


def _kde_call(path, interface, method, args=None, reply=None):
    from gi.repository import Gio, GLib
    bus = _kglobalaccel()
    if bus is None:
        raise ShortcutError("KDE's shortcut service (kglobalaccel) is not running.")
    result = bus.call_sync("org.kde.kglobalaccel", path, interface, method, args,
                           GLib.VariantType.new(reply) if reply else None, Gio.DBusCallFlags.NONE, 3000, None)
    return result.unpack() if result is not None else None


def _kde(method, args=None, reply=None):
    return _kde_call("/kglobalaccel", "org.kde.KGlobalAccel", method, args, reply)


def _launcher_path():
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(app_config._user_home(), ".local", "share")
    return os.path.join(base, "applications", LAUNCHER_FILE)


def _write_launcher():
    def quote(part):
        return f'"{part}"' if re.search(r'[\s"\\$`]', part) else part
    icon = os.path.join(app_config.APP_DIR, "icons", "final", "light", "default.png")
    path = _launcher_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("[Desktop Entry]\nType=Application\n"
                f"Name={NAME}\nComment=Type or paste text and translate it\n"
                f"Exec={' '.join(quote(p) for p in translator_command())}\n"
                f"Icon={icon}\nTerminal=false\nNoDisplay=true\n")
    _rebuild_app_cache()


def _rebuild_app_cache():
    """Let KDE find the launcher file at once (kglobalaccel starts it through KService)."""
    for tool in ("kbuildsycoca6", "kbuildsycoca5"):
        if shutil.which(tool):
            try:
                subprocess.run([tool], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=TIMEOUT)
            except (OSError, subprocess.SubprocessError):
                pass
            return


def _kde_registered():
    try:
        return KDE_COMPONENT_PATH in _kde("allComponents", None, "(ao)")[0]
    except Exception:
        return False


def _kde_current():
    from gi.repository import GLib
    if not _kde_registered():
        return ""
    keys = _kde("shortcutKeys", GLib.Variant("(as)", (KDE_ACTION,)), "(a(ai))")[0]
    return _from_qt_key(keys[0][0][0]) if keys and keys[0][0] and keys[0][0][0] else ""


def _kde_set(text):
    from gi.repository import GLib
    code = _qt_key(text)
    owner = _kde("action", GLib.Variant("(i)", (code,)), "(as)")[0]
    if owner and owner[0] != LAUNCHER_FILE:
        what = owner[3] or owner[1]
        where = owner[2] or owner[0]
        raise ShortcutError(f"{text} is already used by \"{what}\" ({where}).")
    _write_launcher()
    _kde("doRegister", GLib.Variant("(as)", (KDE_ACTION,)))
    result = _kde("setShortcutKeys", GLib.Variant("(asa(ai)u)", (KDE_ACTION, [([code],)],
                                                               SET_PRESENT | NO_AUTOLOADING)),
                  "(a(ai))")[0]
    if not result or not result[0][0] or result[0][0][0] != code:
        raise ShortcutError(f"KDE did not accept {text}.")


def _kde_remove():
    from gi.repository import GLib
    if _kde_registered():
        _kde("doRegister", GLib.Variant("(as)", (KDE_ACTION,)))
        # Without keys first, the shortcut would stay in kglobalshortcutsrc.
        _kde("setShortcutKeys", GLib.Variant("(asa(ai)u)", (KDE_ACTION, [], NO_AUTOLOADING)), "(a(ai))")
        _kde("unregister", GLib.Variant("(ss)", (LAUNCHER_FILE, "_launch")), "(b)")
    try:
        os.remove(_launcher_path())
        _rebuild_app_cache()
    except FileNotFoundError:
        pass


# --------------------------------------------------------------------------- #
# GNOME
# --------------------------------------------------------------------------- #
def _gsettings(*args):
    try:
        result = subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError) as e:
        raise ShortcutError(f"gsettings failed: {e}") from None
    if result.returncode != 0:
        raise ShortcutError(f"gsettings failed: {result.stderr.strip()}")
    return result.stdout.strip()


def _gnome_list():
    value = _gsettings("get", GNOME_SCHEMA, "custom-keybindings")
    value = value[len("@as "):] if value.startswith("@as ") else value
    try:
        return list(ast.literal_eval(value))
    except (ValueError, SyntaxError):
        return []


def _gnome_key(key):
    return [f"{GNOME_SCHEMA}.custom-keybinding:{GNOME_PATH}", key]


def _gnome_current():
    if GNOME_PATH not in _gnome_list():
        return ""
    return _from_gnome_binding(ast.literal_eval(_gsettings("get", *_gnome_key("binding"))))


def _gnome_set(text):
    binding = _gnome_binding(text)
    command = " ".join(f"'{p}'" if " " in p else p for p in translator_command())
    _gsettings("set", *_gnome_key("name"), NAME)
    _gsettings("set", *_gnome_key("command"), command)
    _gsettings("set", *_gnome_key("binding"), binding)
    paths = _gnome_list()
    if GNOME_PATH not in paths:
        _gsettings("set", GNOME_SCHEMA, "custom-keybindings", str(paths + [GNOME_PATH]))


def _gnome_remove():
    paths = _gnome_list()
    if GNOME_PATH in paths:
        _gsettings("set", GNOME_SCHEMA, "custom-keybindings", str([p for p in paths if p != GNOME_PATH]))
    for key in ("name", "command", "binding"):
        try:
            _gsettings("reset", *_gnome_key(key))
        except ShortcutError:
            pass


# --------------------------------------------------------------------------- #
# Windows
# --------------------------------------------------------------------------- #
def _windows_link():
    return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs",
                        WINDOWS_LINK)


def _windows_hotkey(text):
    modifiers, key = parse(text)
    if "Meta" in modifiers:
        raise ShortcutError("Windows doesn't allow the Windows key in shortcuts; use Ctrl and/or Alt.")
    if not modifiers & {"Ctrl", "Alt"}:
        raise ShortcutError("Windows shortcuts need Ctrl and/or Alt.")
    return "+".join([m.upper() for m in MODIFIER_ORDER if m in modifiers] + [key.upper()])


def _powershell(script, env):
    try:
        result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                                capture_output=True, text=True, timeout=TIMEOUT, env={**os.environ, **env},
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        raise ShortcutError(f"PowerShell failed: {e}") from None
    if result.returncode != 0:
        raise ShortcutError(f"PowerShell failed: {result.stderr.strip()[:200]}")
    return result.stdout.strip()


def _windows_current():
    if not os.path.isfile(_windows_link()):
        return ""
    hotkey = _powershell("(New-Object -ComObject WScript.Shell).CreateShortcut($env:TKN_LINK).Hotkey",
                         {"TKN_LINK": _windows_link()})            # e.g. "Alt+Ctrl+T"
    parts = [p.strip() for p in hotkey.split("+") if p.strip()]
    if not parts:
        return ""
    names = {"CTRL": "Ctrl", "ALT": "Alt", "SHIFT": "Shift"}
    try:
        return format_shortcut(*parse(format_shortcut({names.get(p.upper(), p) for p in parts[:-1]}, parts[-1])))
    except ShortcutError:
        return ""


def _windows_set(text):
    hotkey = _windows_hotkey(text)
    command = translator_command()
    # Values go in through the environment, so nothing in them is read as PowerShell code.
    _powershell("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:TKN_LINK); "
                "$s.TargetPath = $env:TKN_TARGET; $s.Arguments = $env:TKN_ARGS; "
                "$s.WorkingDirectory = $env:TKN_DIR; $s.Hotkey = $env:TKN_HOTKEY; $s.Save()",
                {"TKN_LINK": _windows_link(), "TKN_TARGET": command[0],
                 "TKN_ARGS": subprocess.list2cmdline(command[1:]),
                 "TKN_DIR": os.path.dirname(command[0]), "TKN_HOTKEY": hotkey})


def _windows_remove():
    try:
        os.remove(_windows_link())
    except FileNotFoundError:
        pass


# --------------------------------------------------------------------------- #
# Public
# --------------------------------------------------------------------------- #
_BACKENDS = {
    "kde": (_kde_current, _kde_set, _kde_remove),
    "gnome": (_gnome_current, _gnome_set, _gnome_remove),
    "windows": (_windows_current, _windows_set, _windows_remove),
}


def current():
    """The shortcut now set for the translator ("" if none)."""
    backend = _BACKENDS.get(desktop())
    try:
        return backend[0]() if backend else ""
    except Exception as e:
        app_config.log("could not read the translator shortcut:", e)
        return ""


def set_shortcut(text):
    """Register `text` (e.g. "Meta+Shift+T") as the translator shortcut. Raises ShortcutError."""
    backend = _BACKENDS.get(desktop())
    if backend is None:
        raise ShortcutError("Not available on this desktop.")
    text = format_shortcut(*parse(text))
    try:
        backend[1](text)
    except ShortcutError:
        raise
    except Exception as e:
        raise ShortcutError(f"Could not set the shortcut: {e}") from None
    return text


def remove():
    backend = _BACKENDS.get(desktop())
    if backend is None:
        return
    try:
        backend[2]()
    except ShortcutError:
        raise
    except Exception as e:
        raise ShortcutError(f"Could not remove the shortcut: {e}") from None


def remove_everywhere():
    """Remove the shortcut from every desktop it may be set in (for the uninstaller, which
    doesn't know the desktop)."""
    if platform.system() == "Windows":
        _windows_remove()
        return
    if _kglobalaccel() is not None:
        try:
            _kde_remove()
        except Exception as e:
            app_config.log("could not remove the KDE shortcut:", e)
    else:
        try:
            os.remove(_launcher_path())
        except OSError:
            pass
    if shutil.which("gsettings"):
        try:
            if GNOME_PATH in _gnome_list():
                _gnome_remove()
        except ShortcutError as e:
            app_config.log("could not remove the GNOME shortcut:", e)


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--remove"]:
        remove_everywhere()
    else:
        print(__doc__)

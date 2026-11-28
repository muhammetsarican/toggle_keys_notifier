"""Start the notifier at login, or not (the "Start at login" setting; runs as the desktop user).

Linux:
- Installed with the systemd user service (the default): enable / disable that service.
- Installed with --no-service (or no systemd): a desktop autostart entry in
  ~/.config/autostart, which every desktop environment supports.

Windows:
- A value in HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run (no admin
  rights needed) that starts "Toggle Keys Notifier.exe" (next to the menu .exe), or
  `pythonw main.py` when running from the source code.
"""
import os
import platform
import shutil
import subprocess
import sys

import app_config

SERVICE = "toggle_keys_notifier.service"
LAUNCHER_NAME = "toggle-keys-notifier"
AUTOSTART_NAME = "toggle-keys-notifier.desktop"
# Windows
WINDOWS_NOTIFIER_EXE = "Toggle Keys Notifier.exe"   # name used by build_windows.ps1
WINDOWS_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
WINDOWS_RUN_VALUE = "Toggle Keys Notifier"


def _windows_command():
    """Command line that starts the notifier on Windows, or None if it cannot be found."""
    if app_config.IS_FROZEN:
        exe = os.path.join(os.path.dirname(sys.executable), WINDOWS_NOTIFIER_EXE)
        return f'"{exe}"' if os.path.isfile(exe) else None
    main_py = os.path.join(app_config.APP_DIR, "main.py")
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    python = pythonw if os.path.isfile(pythonw) else sys.executable
    return f'"{python}" "{main_py}"'


def _windows_get():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WINDOWS_RUN_KEY) as key:
            return winreg.QueryValueEx(key, WINDOWS_RUN_VALUE)[0]
    except OSError:
        return None


def _windows_set(enabled):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, WINDOWS_RUN_KEY) as key:
        if enabled:
            command = _windows_command()
            if command is None:
                raise RuntimeError(f"{WINDOWS_NOTIFIER_EXE} was not found next to this program.")
            winreg.SetValueEx(key, WINDOWS_RUN_VALUE, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, WINDOWS_RUN_VALUE)
            except FileNotFoundError:
                pass


def _unit_file():
    return os.path.expanduser(f"~/.config/systemd/user/{SERVICE}")


def _autostart_file():
    return os.path.expanduser(f"~/.config/autostart/{AUTOSTART_NAME}")


def _launcher():
    """Command that starts the notifier, or None when this is not an install.sh install."""
    installed = os.path.join(app_config.APP_DIR, LAUNCHER_NAME)
    if os.path.isfile(installed) and os.access(installed, os.X_OK):
        return installed
    return shutil.which(LAUNCHER_NAME)


def uses_service():
    return platform.system() == "Linux" and os.path.isfile(_unit_file()) and shutil.which("systemctl") is not None


def is_available():
    """Whether start-at-login can be managed here (Linux: an install made by install.sh)."""
    if platform.system() == "Windows":
        return _windows_command() is not None
    return uses_service() or _launcher() is not None


def is_enabled():
    if platform.system() == "Windows":
        return _windows_get() is not None
    if uses_service():
        try:
            result = subprocess.run(["systemctl", "--user", "is-enabled", SERVICE],
                                    capture_output=True, text=True, timeout=10)
            return result.stdout.strip() == "enabled"
        except (OSError, subprocess.SubprocessError):
            # Fall back to the symlink systemctl enable creates.
            return os.path.exists(os.path.expanduser(f"~/.config/systemd/user/default.target.wants/{SERVICE}"))
    return os.path.isfile(_autostart_file())


def set_enabled(enabled):
    """Turn start-at-login on or off. Raises OSError / RuntimeError on failure."""
    if platform.system() == "Windows":
        _windows_set(enabled)
        return
    if uses_service():
        result = subprocess.run(["systemctl", "--user", "enable" if enabled else "disable", SERVICE],
                                capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "systemctl failed")
        return
    path = _autostart_file()
    if not enabled:
        if os.path.exists(path):
            os.remove(path)
        return
    launcher = _launcher()
    if launcher is None:
        raise RuntimeError("Install the app with install.sh to start it at login.")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("[Desktop Entry]\n"
                "Type=Application\n"
                f"Name={app_config.APP_NAME}\n"
                "Comment=Shows a notification when a lock key is turned on or off\n"
                f"Exec={launcher}\n"
                "Terminal=false\n"
                "X-GNOME-Autostart-enabled=true\n")

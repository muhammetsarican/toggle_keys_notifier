"""Start the notifier at login, or not (the "Start at login" setting; runs as the desktop user).

- Installed with the systemd user service (the default): enable / disable that service.
- Installed with --no-service (or no systemd): a desktop autostart entry in
  ~/.config/autostart, which every desktop environment supports.
"""
import os
import shutil
import subprocess

import app_config

SERVICE = "toggle_keys_notifier.service"
LAUNCHER_NAME = "toggle-keys-notifier"
AUTOSTART_NAME = "toggle-keys-notifier.desktop"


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
    return os.path.isfile(_unit_file()) and shutil.which("systemctl") is not None


def is_available():
    """Whether start-at-login can be managed here (an install made by install.sh)."""
    return uses_service() or _launcher() is not None


def is_enabled():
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

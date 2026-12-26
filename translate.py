"""Translate the selected text (or the clipboard) and show it in a box.

Bind this to a keyboard shortcut (see the README). Usage: translate.py [--clipboard | --window]
  --clipboard   use the clipboard even when text is selected
  --window      open the translator window instead (type or paste text; tray icon left click,
                or its own shortcut). If one is already open, it is closed instead.
  --at=X,Y      with --window: open it next to this screen position (the tray icon)

On Linux the box is drawn with GTK (real rounded corners, also on Wayland); on Windows, or
when GTK is not available, with CustomTkinter.
"""
import os
import platform
import signal
import subprocess
import sys

import app_config

PID_FILE = "translator_window.pid"


def _is_translator_window(pid):
    """True if `pid` is a running translator window (not a reused process id)."""
    if pid == os.getpid():
        return False
    if platform.system() == "Linux":
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                return b"--window" in f.read().split(b"\0")
        except OSError:
            return False
    try:
        result = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True,
                                text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return False
    name = result.stdout.lower()
    return "translate" in name or "python" in name


def _close_open_window():
    """Close a translator window that is already open: True if there was one. Otherwise this
    process becomes the open one."""
    path = os.path.join(app_config.config_dir(), PID_FILE)
    try:
        with open(path) as f:
            pid = int(f.read().strip())
    except (OSError, ValueError):
        pid = None
    if pid and _is_translator_window(pid):
        try:
            os.kill(pid, signal.SIGTERM)
            return True
        except OSError:
            pass
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(str(os.getpid()))
    except OSError as e:
        app_config.log("could not write", path, e)
    return False


def main():
    if "--window" in sys.argv[1:]:
        if _close_open_window():
            return
        point = None
        for arg in sys.argv[1:]:
            if arg.startswith("--at="):
                try:
                    point = tuple(int(v) for v in arg[5:].split(","))[:2]
                except ValueError:
                    point = None
        if platform.system() == "Linux":
            try:
                from ui.gtk_translator_window import GtkTranslatorWindow
            except (ImportError, ValueError):  # no PyGObject / GTK 3
                pass
            else:
                GtkTranslatorWindow(point).run()
                return
        from ui.translator_window import TranslatorWindow
        TranslatorWindow(point).mainloop()
        return
    clipboard_only = "--clipboard" in sys.argv[1:]
    if platform.system() == "Linux":
        try:
            from ui.gtk_translate_window import GtkTranslateBox
        except (ImportError, ValueError):  # no PyGObject / GTK 3
            pass
        else:
            GtkTranslateBox(clipboard_only).run()
            return
    from ui.translate_window import TranslateBox
    TranslateBox(clipboard_only=clipboard_only).mainloop()


if __name__ == "__main__":
    main()

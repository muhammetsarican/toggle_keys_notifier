import platform
import sys

from ui.main import uiCreate
from backend.main import LockStateWatcher
from updater import start_background_updates

_instance_lock = None


def already_running():
    """Windows: only one notifier at a time (on Linux the systemd service takes care of that)."""
    global _instance_lock
    if platform.system() != "Windows":
        return False
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _instance_lock = kernel32.CreateMutexW(None, False, "Local\\ToggleKeysNotifier")
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


if __name__=="__main__":
    if already_running():
        sys.exit(0)
    root=uiCreate()
    # Only watches the lock state (keyboard LEDs); key presses are never read.
    root.watchLockStates(LockStateWatcher())
    start_background_updates(root)
    root.mainloop()

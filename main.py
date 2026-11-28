from ui.main import uiCreate
from backend.main import LockStateWatcher
from updater import start_background_updates

if __name__=="__main__":
    root=uiCreate()
    # Only watches the lock state (keyboard LEDs); key presses are never read.
    root.watchLockStates(LockStateWatcher())
    start_background_updates(root)
    root.mainloop()

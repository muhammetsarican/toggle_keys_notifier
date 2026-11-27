from ui.main import uiCreate
from backend.main import KeyboardEvent
import keyboard
import time
from updater import start_background_updates

# A press of the same key within this time of the previous one (without a release in between)
# is an OS auto-repeat. Longer than the usual initial repeat delay (250-600 ms).
REPEAT_WINDOW = 1.0

if __name__=="__main__":
    root=uiCreate()
    keyboardkey=KeyboardEvent()

    # Holding a key makes the OS auto-repeat it, which the keyboard library reports as extra
    # presses. Only pass the first press of each hold on, so a held lock key is handled once.
    # The time window keeps a key from being blocked forever if its release event is missed.
    last_press={}

    def on_press(event):
        now=time.monotonic()
        previous=last_press.get(event.scan_code)
        last_press[event.scan_code]=now
        if previous is not None and now-previous<REPEAT_WINDOW:
            return
        keyboardkey.on_key_press(event, root)

    def on_release(event):
        last_press.pop(event.scan_code, None)
        keyboardkey.on_key_release(event, root)

    keyboard.on_press(on_press)
    keyboard.on_release(on_release)
    start_background_updates(root)
    root.mainloop()

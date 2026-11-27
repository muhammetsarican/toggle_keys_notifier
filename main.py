from ui.main import uiCreate
from backend.main import KeyboardEvent
import keyboard
from updater import start_background_updates

if __name__=="__main__":
    root=uiCreate()
    keyboardkey=KeyboardEvent()

    # Holding a key makes the OS auto-repeat it, which the keyboard library reports as extra
    # presses. Only pass the first press of each hold on, so a held lock key is handled once.
    held_keys=set()

    def on_press(event):
        if event.scan_code in held_keys:
            return
        held_keys.add(event.scan_code)
        keyboardkey.on_key_press(event, root)

    keyboard.on_press(on_press)
    keyboard.on_release(lambda event: held_keys.discard(event.scan_code))
    start_background_updates(root)
    root.mainloop()

from ui.main import uiCreate
from backend.main import KeyboardEvent
import keyboard
from updater import start_background_updates

if __name__=="__main__":
    root=uiCreate()
    keyboardkey=KeyboardEvent()
    keyboard.on_press(lambda event:keyboardkey.on_key_press(event, root))
    start_background_updates(root)
    root.mainloop()
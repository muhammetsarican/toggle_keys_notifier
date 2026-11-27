"""Opens the Toggle Keys Notifier menu (Settings and About). Usage: menu.py [--about]"""
import sys

from ui.menu_window import MenuWindow

if __name__ == "__main__":
    MenuWindow(tab="About" if "--about" in sys.argv[1:] else "Settings").mainloop()

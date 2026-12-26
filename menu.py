"""Opens the Toggle Keys Notifier menu (Settings, Translation and About).
Usage: menu.py [--translation | --about]"""
import sys

from ui.menu_window import MenuWindow

if __name__ == "__main__":
    args = sys.argv[1:]
    tab = "About" if "--about" in args else "Translation" if "--translation" in args else "Settings"
    MenuWindow(tab=tab).mainloop()

"""Translate the selected text (or the clipboard) and show it in a box.

Bind this to a keyboard shortcut (see the README). Usage: translate.py [--clipboard]
  --clipboard   use the clipboard even when text is selected

On Linux the box is drawn with GTK (real rounded corners, also on Wayland); on Windows, or
when GTK is not available, with CustomTkinter.
"""
import platform
import sys


def main():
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

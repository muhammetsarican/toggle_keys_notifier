"""Translate the selected text (or the clipboard) and show it in a box.

Bind this to a keyboard shortcut (see the README). Usage: translate.py [--clipboard | --window]
  --clipboard   use the clipboard even when text is selected
  --window      open the translator window instead (type or paste text; tray icon left click)

On Linux the box is drawn with GTK (real rounded corners, also on Wayland); on Windows, or
when GTK is not available, with CustomTkinter.
"""
import platform
import sys


def main():
    if "--window" in sys.argv[1:]:
        from ui.translator_window import TranslatorWindow
        TranslatorWindow().mainloop()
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

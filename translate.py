"""Translate the selected text (or the clipboard) and show it in a box.

Bind this to a keyboard shortcut (see the README). Usage: translate.py [--clipboard]
  --clipboard   use the clipboard even when text is selected
"""
import sys

from ui.translate_window import TranslateBox

if __name__ == "__main__":
    TranslateBox(clipboard_only="--clipboard" in sys.argv[1:]).mainloop()

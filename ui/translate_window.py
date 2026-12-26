"""The translation box: shows the translation of the selected text in the popup's style.

Used on Windows, and on Linux when GTK is not available (ui/gtk_translate_window.py is used
otherwise). It is a borderless window that takes the keyboard focus when it opens (Windows), so
it closes when you click outside it; Escape closes it and Ctrl+C copies. It sits where the key
popups appear (same screen and position settings). A translation stays until it is closed (✕,
Escape or a click outside); short messages close by themselves after a few seconds (not while
the mouse is over them). The translation is copied to the clipboard only when its Copy button
is clicked.
"""
import hashlib
import platform
import threading
import time
import tkinter

import customtkinter as ctk

import app_config
import translator
from ui import active_screen, position, rounded
from ui.main import THEMES

BOX_WIDTH = 420
TEXT_WIDTH = BOX_WIDTH - 40
SOURCE_PREVIEW_CHARS = 120
POLL_MS = 100
# Messages (errors, "turned off") close by themselves; a translation stays until it is closed.
MESSAGE_SHOW_MS = 4000
ACCENT = "#1f6aa5"
ACCENT_HOVER = "#144870"
ERROR_COLOUR = "#e06c6c"


class TranslateBox(ctk.CTk):
    def __init__(self, clipboard_only=False):
        super().__init__()
        self.settings = app_config.load_settings()
        theme = THEMES.get(self.settings.get("theme"), THEMES["dark"])
        self.colours = theme
        ctk.set_appearance_mode(self.settings.get("theme", "dark"))
        self.title("Toggle Keys Notifier: Translate")
        self.overrideredirect(True)          # no frame, and no focus for the window
        self.attributes("-topmost", True)
        self.configure(fg_color=theme["bg"])
        self.withdraw()

        self._result = None
        self._hide_job = None
        self._hovered = False
        self.text = ""
        self.target = self.settings.get("translate_to", "en")
        self.alternative = self.settings.get("translate_alt", "tr")

        self.grid_columnconfigure(0, weight=1)
        header = ctk.CTkFrame(self, fg_color=theme["bg"])
        header.grid(row=0, column=0, padx=16, pady=(12, 0), sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        self.header = ctk.CTkLabel(header, text="TRANSLATING...", anchor="w", text_color=("gray40", "gray62"),
                                   font=ctk.CTkFont(size=11, weight="bold"))
        self.header.grid(row=0, column=0, sticky="w")
        self.copy_button = ctk.CTkButton(header, text="Copy", width=64, height=22, corner_radius=6,
                                         fg_color=("gray78", "gray30"), hover_color=("gray70", "gray36"),
                                         text_color=theme["text"], font=ctk.CTkFont(size=11, weight="bold"),
                                         command=self._on_copy)
        self.swap_button = ctk.CTkButton(header, text="", width=52, height=22, corner_radius=6,
                                         fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="white",
                                         font=ctk.CTkFont(size=11, weight="bold"), command=self._on_swap)
        ctk.CTkButton(header, text="⚙", width=22, height=22, corner_radius=6, fg_color="transparent",
                      text_color=("gray40", "gray62"), hover_color=("gray80", "gray28"),
                      font=ctk.CTkFont(size=16), command=self._on_options).grid(row=0, column=3, padx=(6, 0))
        ctk.CTkButton(header, text="✕", width=22, height=22, corner_radius=6, fg_color="transparent",
                      text_color=("gray40", "gray62"), hover_color=("gray80", "gray28"),
                      font=ctk.CTkFont(size=12), command=self.destroy).grid(row=0, column=4, padx=(2, 0))
        self._copy_reset = None
        self._focused = False
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Control-c>", lambda _e: self._on_copy())
        self.bind("<FocusIn>", lambda _e: setattr(self, "_focused", True), add="+")
        self.bind("<FocusOut>", lambda _e: self.after(80, self._check_focus), add="+")

        self.result = ctk.CTkLabel(self, text="", justify="left", anchor="w", wraplength=TEXT_WIDTH,
                                   text_color=theme["text"], font=ctk.CTkFont(size=16))
        self.result.grid(row=1, column=0, padx=16, pady=(8, 10), sticky="ew")
        # A plain Tk frame: CustomTkinter draws nothing for a 1 px tall frame.
        self.divider = tkinter.Frame(self, height=1, highlightthickness=0, bd=0,
                                     bg="#c7c7c7" if self.settings.get("theme") == "light" else "#4d4d4d")
        self.divider.grid(row=2, column=0, padx=16, sticky="ew")
        self.footer = ctk.CTkLabel(self, text="", justify="left", anchor="w", wraplength=TEXT_WIDTH,
                                   text_color=("gray40", "gray62"), font=ctk.CTkFont(size=11))
        self.footer.grid(row=3, column=0, padx=16, pady=(8, 12), sticky="ew")

        for widget in (self, self.result, self.footer, self.header):
            widget.bind("<Enter>", lambda _e: self._set_hovered(True), add="+")
            widget.bind("<Leave>", lambda _e: self._set_hovered(False), add="+")

        try:
            self.text, self.source = translator.get_text(self, clipboard_only)
        except translator.TranslatorError as e:
            self._show_message(str(e))
            return
        self._start(self.target, self.alternative)

    # ------------------------------------------------------------------ #
    # Translation (network in a thread, results applied on the Tk thread)
    # ------------------------------------------------------------------ #
    def _start(self, target, alternative):
        self.header.configure(text="TRANSLATING...")
        self.swap_button.grid_remove()
        self.copy_button.grid_remove()
        self.result.configure(text=self._preview(self.text), text_color=("gray35", "gray65"))
        self.footer.configure(text="")
        self._place()
        self._result = None
        threading.Thread(target=self._worker, args=(target, alternative), daemon=True).start()
        self.after(POLL_MS, self._poll)

    def _worker(self, target, alternative):
        try:
            self._result = ("ok",) + translator.translate(self.text, target, alternative)
        except translator.TranslatorError as e:
            self._result = ("error", str(e))
        except Exception as e:  # never leave the box waiting
            self._result = ("error", f"Could not translate: {e}")

    def _poll(self):
        if self._result is None:
            self.after(POLL_MS, self._poll)
            return
        if self._result[0] == "error":
            self._show_message(self._result[1], error=True)
            return
        _ok, translation, language, service = self._result
        self.language = language
        self.translation = translation
        self.header.configure(text=f"TRANSLATED TO {translator.LANGUAGES.get(language, language).upper()}")
        other = self.alternative if language == self.target else self.target
        self.other = other
        self.swap_button.configure(text=f"→ {other.split('-')[0].upper()}")
        self.copy_button.configure(text="Copy")
        self.copy_button.grid(row=0, column=1, padx=(6, 0))
        self.swap_button.grid(row=0, column=2, padx=(6, 0))
        self.result.configure(text=translation, text_color=self.colours["text"])
        self.footer.configure(text=f"{translator.service_note(service)} · from the {self.source}\n{self._preview(self.text)}")
        self._place()
        self._cancel_hide()   # stays until closed (✕, Esc or a click outside)

    def _on_options(self):
        """The menu, on its Translation page; this box closes."""
        from ui import tray
        tray.open_translation_settings()
        self.destroy()

    def _on_copy(self):
        """Copy the translation to the clipboard (only when asked)."""
        text = getattr(self, "translation", "")
        if not text:
            return
        # Tell the Translate button that this clipboard change is ours (not a new selection).
        app_config.update_state(own_copy_at=time.time(),
                                own_copy=hashlib.blake2b(text.strip().encode("utf-8"), digest_size=8).hexdigest())
        kept = translator.copy_to_clipboard(text, self)
        self.copy_button.configure(text="Copied ✓")
        if not kept:  # Tk's clipboard on X11: only while this box is open
            self.footer.configure(text="Copied while this box is open. Install xclip or xsel to keep it after.")
        if self._copy_reset is not None:
            self.after_cancel(self._copy_reset)
        self._copy_reset = self.after(1500, lambda: self.copy_button.configure(text="Copy"))

    def _on_swap(self):
        """Translate the same text to the other language."""
        self._cancel_hide()
        self._start(self.other, None)

    # ------------------------------------------------------------------ #
    # Showing, placing and hiding
    # ------------------------------------------------------------------ #
    @staticmethod
    def _preview(text):
        flat = " ".join(text.split())
        return flat if len(flat) <= SOURCE_PREVIEW_CHARS else flat[:SOURCE_PREVIEW_CHARS - 1] + "…"

    def _show_message(self, message, error=False):
        self.header.configure(text="TRANSLATE")
        self.swap_button.grid_remove()
        self.copy_button.grid_remove()
        self.result.configure(text=message, text_color=ERROR_COLOUR if error else self.colours["text"])
        self.divider.grid_remove()
        self.footer.grid_remove()
        self._place()
        self._schedule_hide(MESSAGE_SHOW_MS + (2000 if error else 0))

    def _place(self):
        """Show the box above where the key popups appear (same screen and position settings)."""
        self.update_idletasks()
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        height = self.winfo_reqheight()
        box_w = round(BOX_WIDTH * scaling)
        popup = (round(position.POPUP_WIDTH * scaling), round(position.POPUP_HEIGHT * scaling))
        monitors = position.list_monitors()
        active = None
        if self.settings.get("screen_mode") == "active":
            active, _method = active_screen.detect(monitors, self)
        targets = position.find_monitors(monitors, position.target_names(self.settings, active))
        geometry = f"{BOX_WIDTH}x{round(height / scaling)}"
        if targets:
            monitor = targets[0]
            x, y = position.resolve_offset(self.settings, monitor, popup)
            left, top = position.offset_to_screen(monitor, x, y, popup)
            # Same centre and bottom edge as the key popup, kept on the screen.
            box_left = left + popup[0] / 2 - box_w / 2
            box_top = top + popup[1] - height
            box_left = max(monitor.x, min(monitor.x + monitor.width - box_w, box_left))
            box_top = max(monitor.y, min(monitor.y + monitor.height - height, box_top))
            geometry += f"+{round(box_left)}+{round(box_top)}"
        self.geometry(geometry)
        self.deiconify()
        rounded.round_corners(self)
        if platform.system() == "Windows":
            self.attributes("-topmost", True)
            if not self._focused:
                self.focus_force()   # needed to notice clicks outside (the focus moves away)

    def _check_focus(self):
        """Close when the focus left the box (clicked outside), not when it moved inside it."""
        try:
            if self._focused and self.focus_get() is None:
                self.destroy()
        except Exception:  # already closed, or a popup of another app has the focus
            pass

    def _set_hovered(self, hovered):
        self._hovered = hovered

    def _cancel_hide(self):
        if self._hide_job is not None:
            self.after_cancel(self._hide_job)
            self._hide_job = None

    def _schedule_hide(self, ms):
        self._cancel_hide()
        self._hide_job = self.after(ms, self._hide_when_idle)

    def _hide_when_idle(self):
        self._hide_job = None
        if self._hovered:  # keep it while the mouse is over it
            self._hide_job = self.after(1000, self._hide_when_idle)
            return
        self.destroy()

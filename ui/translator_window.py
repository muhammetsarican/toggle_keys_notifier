"""The translator window: type or paste text and translate it (translate.py --window).

Opened by a left click on the tray icon (while translation is turned on). It uses the same
translator as the translation box (translator.translate: online or offline, as chosen in the
menu). Text that is already in the "Translate to" language goes to the second language, like
the shortcut; the ⇄ button swaps the two for this window. Nothing is translated until the
Translate button (or Ctrl+Enter) is pressed, and the result is copied only with its Copy button.
"""
import hashlib
import os
import platform
import threading
import time

import customtkinter as ctk
from PIL import Image, ImageTk

import app_config
import translator

POLL_MS = 100
COUNT_DELAY_MS = 150
ACCENT = "#1f6aa5"
ACCENT_HOVER = "#144870"
COLOR_DIM_TEXT = ("gray35", "gray65")
COLOR_ERROR = ("#c0392b", "#e57373")
WIDTH, HEIGHT = 560, 520


def set_window_icon(window):
    """The app's icon in the title bar / taskbar (also used by the menu window)."""
    if platform.system() == "Windows":
        # On Windows CustomTkinter replaces the icon with its own unless iconbitmap() is used.
        try:
            window.iconbitmap(os.path.join(app_config.APP_DIR, "icons", "keyboard.ico"))
            return
        except Exception:
            pass
    path = os.path.join(app_config.APP_DIR, "icons", "final", "light", "default.png")
    try:
        window._app_icon = ImageTk.PhotoImage(Image.open(path))
        window.iconphoto(True, window._app_icon)
    except Exception:
        pass


class TranslatorWindow(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.settings = app_config.load_settings()
        ctk.set_appearance_mode(self.settings["theme"])
        self.title(f"{app_config.APP_NAME}: Translator")
        set_window_icon(self)
        self.geometry(f"{WIDTH}x{HEIGHT}")
        self.minsize(420, 380)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self.target = self.settings["translate_to"]
        self.alternative = self.settings["translate_alt"]
        self._result = None
        self._busy = False
        self._count_job = None
        self.translation = ""

        # Languages
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=0, column=0, padx=16, pady=(14, 8), sticky="ew")
        top.grid_columnconfigure(3, weight=1)
        names = list(translator.LANGUAGES.values())
        self._code_of = {name: code for code, name in translator.LANGUAGES.items()}
        ctk.CTkLabel(top, text="Translate to").grid(row=0, column=0, padx=(0, 8))
        self.target_menu = ctk.CTkOptionMenu(top, values=names, width=150, dynamic_resizing=False,
                                             command=lambda name: self._set_languages(target=self._code_of[name]))
        self.target_menu.grid(row=0, column=1)
        ctk.CTkButton(top, text="⇄", width=34, command=self._swap,
                      fg_color=("gray78", "gray30"), hover_color=("gray70", "gray36"),
                      text_color=("gray10", "gray90")).grid(row=0, column=2, padx=8)
        self.alt_label = ctk.CTkLabel(top, text="", font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT,
                                      anchor="w")
        self.alt_label.grid(row=0, column=3, sticky="w")
        engine = "Offline" if self.settings["translation_engine"] == "offline" else "Online"
        ctk.CTkLabel(top, text=engine, font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT
                     ).grid(row=0, column=4, sticky="e")

        # Text
        self.source = ctk.CTkTextbox(self, wrap="word", font=ctk.CTkFont(size=14), height=150)
        self.source.grid(row=1, column=0, padx=16, sticky="nsew")
        self.source.bind("<Control-Return>", self._on_ctrl_enter)
        self.source.bind("<KeyRelease>", lambda _e: self._schedule_count(), add="+")
        self.source.bind("<<Paste>>", lambda _e: self._schedule_count(), add="+")

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=2, column=0, padx=16, pady=8, sticky="ew")
        bar.grid_columnconfigure(0, weight=1)
        self.counter = ctk.CTkLabel(bar, text="", font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT, anchor="w")
        self.counter.grid(row=0, column=0, sticky="w")
        grey = {"fg_color": ("gray78", "gray30"), "hover_color": ("gray70", "gray36"),
                "text_color": ("gray10", "gray90")}
        ctk.CTkButton(bar, text="Paste", width=70, command=self._paste, **grey).grid(row=0, column=1, padx=(0, 6))
        ctk.CTkButton(bar, text="Clear", width=70, command=self._clear, **grey).grid(row=0, column=2, padx=(0, 6))
        self.translate_button = ctk.CTkButton(bar, text="Translate", width=110, fg_color=ACCENT,
                                              hover_color=ACCENT_HOVER, command=self._translate)
        self.translate_button.grid(row=0, column=3)

        # Translation
        self.result = ctk.CTkTextbox(self, wrap="word", font=ctk.CTkFont(size=14), height=150)
        self.result.grid(row=3, column=0, padx=16, sticky="nsew")
        self._show_result("")

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=4, column=0, padx=16, pady=(8, 14), sticky="ew")
        footer.grid_columnconfigure(0, weight=1)
        self.status = ctk.CTkLabel(footer, text="Ctrl+Enter translates.", font=ctk.CTkFont(size=11),
                                   text_color=COLOR_DIM_TEXT, anchor="w", justify="left", wraplength=WIDTH - 140)
        self.status.grid(row=0, column=0, sticky="w")
        self.copy_button = ctk.CTkButton(footer, text="Copy", width=80, command=self._copy, state="disabled", **grey)
        self.copy_button.grid(row=0, column=1)

        self._set_languages()
        self._count()
        self.after(100, self.source.focus_set)

    # ---- languages ---------------------------------------------------------
    def _set_languages(self, target=None):
        if target is not None:
            if target == self.alternative:   # picked the second language: swap the two
                self.alternative = self.target
            self.target = target
        self.target_menu.set(translator.LANGUAGES.get(self.target, self.target))
        other = translator.LANGUAGES.get(self.alternative, self.alternative)
        self.alt_label.configure(text=f"(text already in it goes to {other})")

    def _swap(self):
        self.target, self.alternative = self.alternative, self.target
        self._set_languages()
        if self._text() and not self._busy:
            self._translate()

    # ---- text --------------------------------------------------------------
    def _text(self):
        return self.source.get("1.0", "end").strip()

    def _schedule_count(self):
        if self._count_job is not None:
            self.after_cancel(self._count_job)
        self._count_job = self.after(COUNT_DELAY_MS, self._count)

    def _count(self):
        """'812/5000 characters' (or bytes while MyMemory translates), red when too long."""
        self._count_job = None
        limit, unit = translator.current_limit()
        count = translator.measure(self._text(), unit)
        self.counter.configure(text=f"{count:,}/{limit:,} {unit}",
                               text_color=COLOR_ERROR if count > limit else COLOR_DIM_TEXT)
        return count <= limit

    def _paste(self):
        try:
            text = self.clipboard_get()
        except Exception:
            text = ""
        if text:
            self.source.insert("insert", text)
            self._count()
        self.source.focus_set()

    def _clear(self):
        self.source.delete("1.0", "end")
        self._show_result("")
        self.status.configure(text="Ctrl+Enter translates.", text_color=COLOR_DIM_TEXT)
        self._count()
        self.source.focus_set()

    def _on_ctrl_enter(self, _event):
        self._translate()
        return "break"   # no new line

    # ---- translating (network in a thread, results applied on the Tk thread) -----
    def _translate(self):
        text = self._text()
        if self._busy or not text:
            return
        if not self._count():
            self.status.configure(text="The text is too long for the translator.", text_color=COLOR_ERROR)
            return
        self._busy = True
        self.translate_button.configure(text="Translating...", state="disabled")
        self.status.configure(text="Translating...", text_color=COLOR_DIM_TEXT)
        self._result = None
        threading.Thread(target=self._worker, args=(text, self.target, self.alternative), daemon=True).start()
        self.after(POLL_MS, self._poll)

    def _worker(self, text, target, alternative):
        try:
            self._result = ("ok",) + translator.translate(text, target, alternative)
        except translator.TranslatorError as e:
            self._result = ("error", str(e))
        except Exception as e:  # never leave the window waiting
            self._result = ("error", f"Could not translate: {e}")

    def _poll(self):
        if self._result is None:
            self.after(POLL_MS, self._poll)
            return
        result, self._result = self._result, None
        self._busy = False
        self.translate_button.configure(text="Translate", state="normal")
        if result[0] == "error":
            self._show_result("")
            self.status.configure(text=result[1], text_color=COLOR_ERROR)
            return
        _ok, translation, language, service = result
        self._show_result(translation)
        self.status.configure(text=f"To {translator.LANGUAGES.get(language, language)} · "
                                   f"{translator.service_note(service)}", text_color=COLOR_DIM_TEXT)
        self._count()   # the limit can change (e.g. MyMemory while Google refuses)

    def _show_result(self, text):
        self.translation = text
        self.result.configure(state="normal")
        self.result.delete("1.0", "end")
        self.result.insert("1.0", text)
        self.result.configure(state="disabled")   # selectable, not editable
        if hasattr(self, "copy_button"):
            self.copy_button.configure(state="normal" if text else "disabled", text="Copy")

    def _copy(self):
        if not self.translation:
            return
        # Tell the Translate button that this clipboard change is ours (not a new selection).
        app_config.update_state(own_copy_at=time.time(),
                                own_copy=hashlib.blake2b(self.translation.strip().encode("utf-8"),
                                                         digest_size=8).hexdigest())
        translator.copy_to_clipboard(self.translation, self)
        self.copy_button.configure(text="Copied ✓")
        self.after(1500, lambda: self.copy_button.winfo_exists() and self.copy_button.configure(text="Copy"))

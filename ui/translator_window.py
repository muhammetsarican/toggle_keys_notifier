"""The translator window (translate.py --window): type or paste text and translate it.

Opened by a left click on the tray icon, next to the icon. Drawn like the translation box
(ui/translate_window.py: the popup's colours, title, small buttons, rounded corners) and closed
like a tray popup: by a click outside it (Windows), by moving the mouse more than AWAY_DISTANCE
px away from it (once it has been near it; not on Wayland, where the pointer can't be seen),
Escape, ✕, or the tray icon again. On Linux
ui/gtk_translator_window.py is used; this one is the fallback without GTK (there a normal window
with a frame, since a frameless Tk window cannot get the keyboard focus on Linux).

"→ XX" translates to the other language, like in the box; the result is copied only with Copy.
"""
import hashlib
import os
import platform
import threading
import time
import tkinter

import customtkinter as ctk
from PIL import Image, ImageTk

import app_config
import translator
from ui import active_screen, position, rounded
from ui.main import THEMES

WIDTH = 540
TEXT_WIDTH = WIDTH - 32
POLL_MS = 100
AWAY_DISTANCE = 200   # px from the window's edges: the mouse further away closes it (as in GTK)
MARGIN = 12
ACCENT = "#1f6aa5"
ACCENT_HOVER = "#144870"
ERROR_COLOUR = "#e06c6c"
DIM = ("gray40", "gray62")
BUTTON = {"fg_color": ("gray78", "gray30"), "hover_color": ("gray70", "gray36")}
FIELD = {"dark": "#2e2e2e", "light": "#f7f7f7"}
DIVIDER = {"dark": "#4d4d4d", "light": "#c7c7c7"}   # as in the GTK box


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
    def __init__(self, point=None):
        super().__init__()
        self.settings = app_config.load_settings()
        theme_name = self.settings.get("theme") if self.settings.get("theme") in THEMES else "dark"
        theme = THEMES[theme_name]
        self.colours = theme
        ctk.set_appearance_mode(theme_name)
        self.title(f"{app_config.APP_NAME}: Translator")
        set_window_icon(self)
        self._popup = platform.system() == "Windows"
        if self._popup:
            self.overrideredirect(True)      # no frame, like the translation box
        self.attributes("-topmost", True)
        self.configure(fg_color=theme["bg"])
        self.withdraw()
        self.point = point
        self.target = self.settings["translate_to"]
        self.alternative = self.settings["translate_alt"]
        self.translation = ""
        self._result = None
        self._busy = False
        self._focused = False
        self._copy_reset = None
        self.grid_columnconfigure(0, weight=1)
        small = ctk.CTkFont(size=11, weight="bold")

        # TRANSLATE TO [English ▾]            [→ TR] [⚙] [✕]
        header = ctk.CTkFrame(self, fg_color=theme["bg"])
        header.grid(row=0, column=0, padx=16, pady=(12, 0), sticky="ew")
        header.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(header, text="TRANSLATE TO", text_color=DIM, font=small).grid(row=0, column=0, padx=(0, 6))
        names = list(translator.LANGUAGES.values())
        self._code_of = {name: code for code, name in translator.LANGUAGES.items()}
        self.language_menu = ctk.CTkOptionMenu(header, values=names, width=120, height=22, corner_radius=6,
                                               font=small, dropdown_font=ctk.CTkFont(size=12),
                                               fg_color=BUTTON["fg_color"], button_color=BUTTON["fg_color"],
                                               button_hover_color=BUTTON["hover_color"], text_color=theme["text"],
                                               dynamic_resizing=False,
                                               command=lambda name: self._choose_target(self._code_of[name]))
        self.language_menu.grid(row=0, column=1)
        self.swap_button = ctk.CTkButton(header, text="", width=52, height=22, corner_radius=6, fg_color=ACCENT,
                                         hover_color=ACCENT_HOVER, text_color="white", font=small,
                                         command=self._swap)
        self.swap_button.grid(row=0, column=3, padx=(6, 0))
        ctk.CTkButton(header, text="⚙", width=22, height=22, corner_radius=6, fg_color="transparent",
                      text_color=DIM, hover_color=("gray80", "gray28"), font=ctk.CTkFont(size=16),
                      command=self._on_options).grid(row=0, column=4, padx=(6, 0))
        ctk.CTkButton(header, text="✕", width=22, height=22, corner_radius=6, fg_color="transparent",
                      text_color=DIM, hover_color=("gray80", "gray28"), font=ctk.CTkFont(size=12),
                      command=self.destroy).grid(row=0, column=5, padx=(2, 0))

        # The text
        self.source = ctk.CTkTextbox(self, wrap="word", height=170, corner_radius=8, border_width=0,
                                     fg_color=FIELD[theme_name], text_color=theme["text"], font=ctk.CTkFont(size=15))
        self.source._textbox.configure(insertbackground=theme["text"])   # the cursor in the text's colour
        self.source.grid(row=1, column=0, padx=16, pady=(8, 0), sticky="ew")
        self.source.bind("<Shift-Return>", self._on_ctrl_enter)     # Enter alone: a new line
        self.source.bind("<Control-Return>", self._on_ctrl_enter)
        self.source.bind("<KeyRelease>", lambda _e: self._count(), add="+")

        # 30/5,000 characters                  [Paste] [Translate]
        actions = ctk.CTkFrame(self, fg_color=theme["bg"])
        actions.grid(row=2, column=0, padx=16, pady=(8, 0), sticky="ew")
        actions.grid_columnconfigure(0, weight=1)
        self.counter = ctk.CTkLabel(actions, text="", text_color=DIM, font=ctk.CTkFont(size=11), anchor="w")
        self.counter.grid(row=0, column=0, sticky="w")
        ctk.CTkButton(actions, text="Paste", width=64, height=22, corner_radius=6, text_color=theme["text"],
                      font=small, command=self._paste, **BUTTON).grid(row=0, column=1, padx=(6, 0))
        self.translate_button = ctk.CTkButton(actions, text="Translate", width=86, height=22, corner_radius=6,
                                              fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="white",
                                              font=small, command=self._translate)
        self.translate_button.grid(row=0, column=2, padx=(6, 0))

        # The translation (hidden until there is one)
        # A plain Tk frame: CustomTkinter draws nothing for a 1 px tall frame.
        self.divider = tkinter.Frame(self, height=1, bg=DIVIDER[theme_name], highlightthickness=0, bd=0)
        self.result = ctk.CTkLabel(self, text="", justify="left", anchor="w", wraplength=TEXT_WIDTH,
                                   text_color=theme["text"], font=ctk.CTkFont(size=16))
        footer = ctk.CTkFrame(self, fg_color=theme["bg"])
        footer.grid_columnconfigure(0, weight=1)
        self.footer = ctk.CTkLabel(footer, text="", text_color=DIM, font=ctk.CTkFont(size=11), anchor="w",
                                   justify="left", wraplength=TEXT_WIDTH - 80)
        self.footer.grid(row=0, column=0, sticky="w")
        self.copy_button = ctk.CTkButton(footer, text="Copy", width=64, height=22, corner_radius=6,
                                         text_color=theme["text"], font=small, command=self._copy, **BUTTON)
        self.copy_button.grid(row=0, column=1, padx=(6, 0))
        self._footer_frame = footer
        self._bottom = ctk.CTkFrame(self, height=12, fg_color=theme["bg"])   # bottom padding
        self._bottom.grid(row=6, column=0)

        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<FocusIn>", lambda _e: setattr(self, "_focused", True), add="+")
        self.bind("<FocusOut>", lambda _e: self.after(80, self._check_focus), add="+")
        self._set_languages()
        self._count()
        self._place()
        self.after(50, self.source.focus_set)
        self._pointer_was_near = False
        if not active_screen.is_wayland_session():   # Wayland: the pointer is seen only over our windows
            self.after(POLL_MS, self._watch_pointer)

    # ---- languages ---------------------------------------------------------
    def _set_languages(self):
        self.language_menu.set(translator.LANGUAGES.get(self.target, self.target))
        self.swap_button.configure(text=f"→ {self.alternative.split('-')[0].upper()}")

    def _choose_target(self, code):
        if code == self.alternative:   # picked the other language: swap the two
            self.alternative = self.target
        self.target = code
        self._set_languages()
        if self._text() and not self._busy:
            self._translate()

    def _on_options(self):
        """The menu, on its Translation page; this window closes."""
        from ui import tray
        tray.open_translation_settings()
        self.destroy()

    def _swap(self):
        self.target, self.alternative = self.alternative, self.target
        self._set_languages()
        if self._text() and not self._busy:
            self._translate()

    # ---- text --------------------------------------------------------------
    def _text(self):
        return self.source.get("1.0", "end").strip()

    def _count(self):
        """'812/5000 characters' (or bytes while MyMemory translates); red when too long."""
        limit, unit = translator.current_limit()
        count = translator.measure(self._text(), unit)
        self.counter.configure(text=f"{count:,}/{limit:,} {unit} · Shift+Enter translates",
                               text_color=ERROR_COLOUR if count > limit else DIM)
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

    def _on_ctrl_enter(self, _event):
        self._translate()
        return "break"   # no new line

    # ---- translating (network in a thread, results applied on the Tk thread) -----
    def _translate(self):
        text = self._text()
        if self._busy or not text:
            return
        if not self._count():
            self._show_result("The text is too long for the translator.", error=True)
            return
        self._busy = True
        self.translate_button.configure(text="Translating...")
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
        self.translate_button.configure(text="Translate")
        if result[0] == "error":
            self._show_result(result[1], error=True)
            return
        _ok, translation, language, service = result
        self._show_result(translation, footer=f"To {translator.LANGUAGES.get(language, language)} · "
                                              f"{translator.service_note(service)}")
        self._count()   # the limit can change (e.g. MyMemory while Google refuses)

    def _show_result(self, text, footer="", error=False):
        self.translation = "" if error else text
        self.divider.grid(row=3, column=0, padx=16, pady=(10, 0), sticky="ew")
        self.result.configure(text=text, text_color=ERROR_COLOUR if error else self.colours["text"])
        self.result.grid(row=4, column=0, padx=16, pady=(8, 0), sticky="ew")
        self.footer.configure(text=footer)
        self._footer_frame.grid(row=5, column=0, padx=16, pady=(8, 0), sticky="ew")
        if self.translation:
            self.copy_button.grid()
            self.copy_button.configure(text="Copy")
        else:
            self.copy_button.grid_remove()
        self._place()

    def _copy(self):
        if not self.translation:
            return
        # Tell the Translate button that this clipboard change is ours (not a new selection).
        app_config.update_state(own_copy_at=time.time(),
                                own_copy=hashlib.blake2b(self.translation.strip().encode("utf-8"),
                                                         digest_size=8).hexdigest())
        translator.copy_to_clipboard(self.translation, self)
        self.copy_button.configure(text="Copied ✓")
        if self._copy_reset is not None:
            self.after_cancel(self._copy_reset)
        self._copy_reset = self.after(1500, lambda: self.copy_button.configure(text="Copy"))

    # ---- placing and closing -----------------------------------------------
    def _place(self):
        """Next to the tray icon: above it when the tray is at the bottom of the screen (Windows'
        taskbar), below it at the top; without the click position, at the pointer."""
        self.update_idletasks()
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        width, height = round(WIDTH * scaling), self.winfo_reqheight()
        point = self.point or self.winfo_pointerxy()
        monitors = position.list_monitors()
        monitor = next((m for m in monitors if m.x <= point[0] < m.x + m.width
                        and m.y <= point[1] < m.y + m.height), None) or position.primary_monitor(monitors)
        geometry = f"{WIDTH}x{round(height / scaling)}"
        if monitor is not None:
            margin = round(MARGIN * scaling)
            left = point[0] - width / 2
            below = point[1] < monitor.y + monitor.height / 2
            top = point[1] + margin if below else point[1] - margin - height
            left = max(monitor.x + margin, min(monitor.x + monitor.width - width - margin, left))
            top = max(monitor.y + margin, min(monitor.y + monitor.height - height - margin, top))
            geometry += f"+{round(left)}+{round(top)}"
        self.geometry(geometry)
        self.deiconify()
        if self._popup:
            rounded.round_corners(self)
            if not self._focused:
                self.focus_force()   # to type, and to notice clicks outside (the focus moves away)

    def _watch_pointer(self):
        """Close when the mouse is far away from the window, once it has been near it."""
        try:
            dropdown = getattr(self.language_menu, "_dropdown_menu", None)
            if dropdown is None or not dropdown.winfo_ismapped():   # the list may reach further out
                x, y = self.winfo_pointerxy()
                left, top = self.winfo_rootx(), self.winfo_rooty()
                dx = max(left - x, 0, x - (left + self.winfo_width()))
                dy = max(top - y, 0, y - (top + self.winfo_height()))
                distance = round(AWAY_DISTANCE * ctk.ScalingTracker.get_window_scaling(self))
                if dx * dx + dy * dy <= distance * distance:
                    self._pointer_was_near = True
                elif self._pointer_was_near:
                    self.destroy()
                    return
            self.after(POLL_MS, self._watch_pointer)
        except Exception:  # closed meanwhile
            pass

    def _check_focus(self):
        """Close when the focus left the window (clicked outside), not when it moved inside it
        or to the language list."""
        try:
            if not self._popup or not self._focused or self.focus_get() is not None:
                return
            dropdown = getattr(self.language_menu, "_dropdown_menu", None)
            if dropdown is not None and dropdown.winfo_ismapped():
                return
            self.destroy()
        except Exception:  # already closed, or a popup of another app has the focus
            pass

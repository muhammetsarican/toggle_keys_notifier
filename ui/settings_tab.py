import copy
import os
import platform
import subprocess
import threading
import tkinter
import webbrowser

import customtkinter as ctk
from PIL import Image

import app_config
import autostart
import offline_translator
import sound
import system_shortcut
import translator
from ui import tray
from ui import active_screen, position
from ui.main import THEMES as POPUP_THEMES

CANVAS_WIDTH = 640
CANVAS_MIN_HEIGHT = 140
CANVAS_MAX_HEIGHT = 300
CANVAS_PADDING = 14
# Dragging within this many canvas pixels of a centre line snaps to it.
SNAP_DISTANCE = 3
PREVIEW_MS = 2500
SCREENS_PER_ROW = 3
MODE_LABELS = {"selected": "Selected screens", "active": "Active screen"}
# How often the detected active screen is refreshed while the Settings tab is open.
ACTIVE_STATUS_MS = 1000

COLOR_ACCENT = "#1f6aa5"
CARD_RADIUS = 12
CARD_COLOR = ("#e1e1e1", "#2b2b2b")     # (light theme, dark theme)
MONITOR_RADIUS = 8
COLOR_WARNING = ("#b06a00", "#e0a050")   # (light theme, dark theme)
COLOR_DIM_TEXT = ("gray35", "gray70")
COLOR_LINK = "#4a9eda"
COLOR_ERROR = ("#c0392b", "#e57373")
THEME_LABELS = {"dark": "Dark", "light": "Light"}
ENGINE_LABELS = {"online": "Online", "offline": "Offline"}
OFFLINE_POLL_MS = 200
# Monitor map colours per theme (the canvas background matches the window background).
PALETTES = {
    "dark":  {"bg": "#2b2b2b", "monitor": "#3a3a3a", "selected": "#4a4a4a", "border": "#5c5c5c",
              "center": "#7a7a7a", "text": "#c8c8c8"},
    "light": {"bg": "#e1e1e1", "monitor": "#cdcdcd", "selected": "#c9dcee", "border": "#a8a8a8",
              "center": "#8a8a8a", "text": "#333333"},
}


class SettingsTab(ctk.CTkFrame):
    """A settings page of the menu. section="general" (the Settings tab): theme, start at login,
    sound, notification switches per toggle key, the screens the popup is shown on and its
    position (the same offset from the centre on every selected screen). section="translation"
    (the Translation tab): translating selected text, the tray icon and the translator shortcut."""

    def __init__(self, master, on_layout_change=None, section="general"):
        super().__init__(master, fg_color="transparent")
        # Called when the content size changes (e.g. the monitor map), so the window can refit.
        self._on_layout_change = on_layout_change or (lambda: None)

        self.settings = app_config.load_settings()
        self.vars = {}
        self.monitors = []
        self.screen_vars = []
        self._drag = None          # (grab dx, grab dy) while dragging
        self._anchor = None        # monitor whose box is being dragged / whose offset is shown
        self._previews = []
        self._preview_job = None
        self._status_job = None

        self.grid_columnconfigure(0, weight=1)
        if section == "translation":
            self._build_translate_section(0)
            return
        self._build_general_section()
        self._build_key_section()
        self._build_position_section()
        self._refresh_monitors()

    # ------------------------------------------------------------------ #
    # Layout
    # ------------------------------------------------------------------ #
    def _card(self, index):
        """A rounded card for one section of the settings."""
        card = ctk.CTkFrame(self, corner_radius=CARD_RADIUS, fg_color=CARD_COLOR)
        card.grid(row=index, column=0, padx=14, pady=(12 if index == 0 else 0, 8), sticky="ew")
        card.grid_columnconfigure(0, weight=1)
        return card

    @staticmethod
    def _section_title(card, text, row, top=10):
        ctk.CTkLabel(card, text=text, font=ctk.CTkFont(size=16, weight="bold"), anchor="w"
                     ).grid(row=row, column=0, padx=16, pady=(top, 6), sticky="ew")

    def _build_general_section(self):
        card = self._card(0)
        self._section_title(card, "General", 0)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.grid(row=1, column=0, padx=16, pady=(0, 14), sticky="ew")
        ctk.CTkLabel(row, text="Theme").grid(row=0, column=0, padx=(0, 10))
        self.theme_button = ctk.CTkSegmentedButton(row, values=list(THEME_LABELS.values()),
                                                   command=self._on_theme_changed)
        self.theme_button.set(THEME_LABELS[self.settings["theme"]])
        self.theme_button.grid(row=0, column=1, padx=(0, 28))

        self.autostart_var = ctk.BooleanVar(value=False)
        self.autostart_switch = ctk.CTkSwitch(row, text="Start at login", variable=self.autostart_var,
                                              command=self._on_autostart_changed)
        self.autostart_switch.grid(row=0, column=2, padx=(0, 20), sticky="w")

        self.sound_var = ctk.BooleanVar(value=self.settings["play_sound"])
        self.sound_switch = ctk.CTkSwitch(row, text="Play sound", variable=self.sound_var,
                                          command=self._on_sound_changed)
        self.sound_switch.grid(row=0, column=3, sticky="w")
        self.sound_button = ctk.CTkButton(row, text="▶", width=28, command=self._on_sound_preview)
        self.sound_button.grid(row=0, column=4, padx=(6, 20))

        # Notes (why an option is unavailable / errors), under the options.
        self.general_note = ctk.CTkLabel(row, text="", font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT,
                                         justify="left", anchor="w")
        notes = []
        if autostart.is_available():
            self.autostart_var.set(autostart.is_enabled())
        else:
            self.autostart_switch.configure(state="disabled")
            notes.append("Start at login: Toggle Keys Notifier.exe was not found next to this program."
                         if platform.system() == "Windows"
                         else "Start at login: available when installed with install.sh.")
        if not sound.is_available():
            self.sound_switch.configure(state="disabled")
            self.sound_button.configure(state="disabled")
            notes.append("Play sound: no audio player found (pw-play, paplay or aplay).")
        self._set_general_note("\n".join(notes))

    def _build_key_section(self):
        card = self._card(1)
        self._section_title(card, "Show notification for", 2)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.grid(row=3, column=0, padx=16, sticky="ew")
        for column, (name, label) in enumerate(app_config.KEY_LABELS.items()):
            var = ctk.BooleanVar(value=self.settings[name])
            self.vars[name] = var
            ctk.CTkSwitch(row, text=label, variable=var, onvalue=True, offvalue=False,
                          command=lambda n=name: self._update_settings(**{n: bool(self.vars[n].get())}),
                          font=ctk.CTkFont(size=14)).grid(row=0, column=column, padx=(0, 24), pady=(4, 14), sticky="w")

    def _build_position_section(self):
        card = self._card(2)
        self._section_title(card, "Screens and position", 4)

        # Where to show the popup: the ticked screens, or only the active one
        mode = ctk.CTkFrame(card, fg_color="transparent")
        mode.grid(row=5, column=0, padx=16, pady=(0, 8), sticky="ew")
        ctk.CTkLabel(mode, text="Show on").grid(row=0, column=0, padx=(0, 10))
        self.mode_button = ctk.CTkSegmentedButton(mode, values=list(MODE_LABELS.values()),
                                                  command=self._on_mode_changed)
        self.mode_button.grid(row=0, column=1)
        self.active_status = ctk.CTkLabel(mode, text="", font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT,
                                          justify="left", anchor="w")
        self.active_status.grid(row=0, column=2, padx=(14, 0), sticky="w")

        # Screen selection: one checkbox per monitor (filled in by _refresh_monitors)
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.grid(row=6, column=0, padx=16, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        self.screens_frame = ctk.CTkFrame(top, fg_color="transparent")
        self.screens_frame.grid(row=0, column=0, sticky="w")
        ctk.CTkButton(top, text="⟳", width=32, command=self._refresh_monitors).grid(row=0, column=1, padx=(8, 0))
        self.screens_hint = ctk.CTkLabel(card, text="", font=ctk.CTkFont(size=11), text_color=COLOR_WARNING)

        # Monitor map with the draggable popups
        self.canvas_height = CANVAS_MIN_HEIGHT
        self.canvas = ctk.CTkCanvas(card, width=CANVAS_WIDTH, height=self.canvas_height, bg=self._palette()["bg"],
                                    highlightthickness=0, cursor="fleur")
        self.canvas.grid(row=8, column=0, padx=16, pady=(10, 4))
        self.canvas.bind("<ButtonPress-1>", self._on_drag_start)
        self.canvas.bind("<B1-Motion>", self._on_drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._on_drag_end)
        ctk.CTkLabel(card, text="The same position is used on every screen the popup is shown on. Drag a blue\n"
                                "box, or move it with the arrow keys (Shift = 10 px). Positions are measured\n"
                                "from the centre of the screen (x → right, y → down).",
                     font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT, justify="left"
                     ).grid(row=9, column=0, padx=16, sticky="w")
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.winfo_toplevel().bind(f"<KeyPress-{key}>", lambda e, dx=dx, dy=dy: self._on_nudge(e, dx, dy))

        # Locks, exact values and readout
        controls = ctk.CTkFrame(card, fg_color="transparent")
        controls.grid(row=10, column=0, padx=16, pady=(10, 0), sticky="ew")
        self.lock_x_var = ctk.BooleanVar(value=self.settings["lock_x"])
        self.lock_y_var = ctk.BooleanVar(value=self.settings["lock_y"])
        ctk.CTkSwitch(controls, text="Lock X to centre", variable=self.lock_x_var,
                      command=self._on_lock_changed).grid(row=0, column=0, padx=(0, 20), sticky="w")
        ctk.CTkSwitch(controls, text="Lock Y to centre", variable=self.lock_y_var,
                      command=self._on_lock_changed).grid(row=0, column=1, sticky="w")

        values = ctk.CTkFrame(card, fg_color="transparent")
        values.grid(row=11, column=0, padx=16, pady=(10, 0), sticky="ew")
        self.entries = {}
        for column, axis in enumerate(("x", "y")):
            ctk.CTkLabel(values, text=axis.upper()).grid(row=0, column=column * 2, padx=(0 if axis == "x" else 16, 6))
            entry = ctk.CTkEntry(values, width=80, justify="right")
            entry.grid(row=0, column=column * 2 + 1)
            entry.bind("<Return>", lambda _e: self._on_entry_changed())
            entry.bind("<FocusOut>", lambda _e: self._on_entry_changed())
            self.entries[axis] = entry
        self.readout = ctk.CTkLabel(values, text="", font=ctk.CTkFont(family="monospace", size=14, weight="bold"))
        self.readout.grid(row=0, column=4, padx=(20, 0))

        buttons = ctk.CTkFrame(card, fg_color="transparent")
        buttons.grid(row=12, column=0, padx=16, pady=(16, 14), sticky="ew")
        buttons.grid_columnconfigure(0, weight=1)
        ctk.CTkButton(buttons, text="Reset", width=90, fg_color=("gray60", "gray30"), hover_color=("gray50", "gray40"),
                      command=self._on_reset).grid(row=0, column=1, padx=(0, 10))
        ctk.CTkButton(buttons, text="Test", width=90, command=self._on_test).grid(row=0, column=2)

    def _build_translate_section(self, index):
        """Translate selection (translate.py, the Translate button, the tray item): off by default.
        Its options are shown only while it is turned on."""
        card = self._card(index)
        header = ctk.CTkFrame(card, fg_color="transparent")
        header.grid(row=0, column=0, padx=16, pady=(10, 6), sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(header, text="Translate selection", font=ctk.CTkFont(size=16, weight="bold"), anchor="w"
                     ).grid(row=0, column=0, sticky="w")
        self.translation_var = ctk.BooleanVar(value=self.settings["translation_enabled"])
        ctk.CTkSwitch(header, text="", width=46, variable=self.translation_var,
                      command=self._on_translation_toggled).grid(row=0, column=1, sticky="e")

        self.translation_off_note = ctk.CTkLabel(
            card, text="Off. Turn it on to translate selected (or copied) text with a keyboard shortcut or a "
                       "Translate button. Text is sent to online translators only while this is on.",
            font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT, justify="left", anchor="w",
            wraplength=CANVAS_WIDTH)
        self.translation_body = body = ctk.CTkFrame(card, fg_color="transparent")
        body.grid_columnconfigure(0, weight=1)

        # Online (Google Translate, MyMemory) or offline (models that run on this computer).
        engine = ctk.CTkFrame(body, fg_color="transparent")
        engine.grid(row=0, column=0, padx=16, pady=(0, 10), sticky="ew")
        ctk.CTkLabel(engine, text="Translate with").grid(row=0, column=0, padx=(0, 8))
        self.engine_button = ctk.CTkSegmentedButton(
            engine, values=list(ENGINE_LABELS.values()),
            command=lambda label: self._on_engine_changed(
                next(k for k, v in ENGINE_LABELS.items() if v == label)))
        self.engine_button.set(ENGINE_LABELS[self.settings["translation_engine"]])
        self.engine_button.grid(row=0, column=1, sticky="w")
        self.engine_note = ctk.CTkLabel(engine, text="", font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT)
        self.engine_note.grid(row=0, column=2, padx=(12, 0), sticky="w")

        row = ctk.CTkFrame(body, fg_color="transparent")
        row.grid(row=1, column=0, padx=16, sticky="ew")
        names = list(translator.LANGUAGES.values())
        code_of = {name: code for code, name in translator.LANGUAGES.items()}
        for column, (label, key) in enumerate((("Translate to", "translate_to"),
                                               ("If already in it, to", "translate_alt"))):
            ctk.CTkLabel(row, text=label).grid(row=0, column=column * 2, padx=(0 if column == 0 else 24, 8))
            menu = ctk.CTkOptionMenu(row, values=names, width=170, dynamic_resizing=False,
                                     command=lambda name, k=key: self._on_language_changed(**{k: code_of[name]}))
            menu.set(translator.LANGUAGES.get(self.settings[key], self.settings[key]))
            menu.grid(row=0, column=column * 2 + 1)

        # "Translate" button next to selected text; whether it works here is checked in the
        # background (it takes a moment on Wayland), the first time the options are shown.
        selection = ctk.CTkFrame(body, fg_color="transparent")
        selection.grid(row=2, column=0, padx=16, pady=(10, 0), sticky="ew")
        self.selection_var = ctk.BooleanVar(value=self.settings["selection_button"])
        text = ("Show a Translate button when text is copied" if platform.system() == "Windows"
                else "Show a Translate button next to selected text")
        self.selection_switch = ctk.CTkSwitch(selection, text=text, variable=self.selection_var, state="disabled",
                                              command=lambda: self._update_settings(
                                                  selection_button=bool(self.selection_var.get())))
        self.selection_switch.grid(row=0, column=0, sticky="w")
        styles = {"icon_text": "Icon + text", "icon": "Icon"}
        self.style_button = ctk.CTkSegmentedButton(
            selection, values=list(styles.values()), state="disabled",
            command=lambda label: self._update_settings(
                selection_button_style=next(k for k, v in styles.items() if v == label)))
        self.style_button.set(styles.get(self.settings["selection_button_style"], "Icon + text"))
        self.style_button.grid(row=0, column=1, padx=(16, 0), sticky="w")
        self.selection_note = ctk.CTkLabel(selection, text="checking...", font=ctk.CTkFont(size=11),
                                           text_color=COLOR_DIM_TEXT)
        self.selection_note.grid(row=0, column=2, padx=(12, 0), sticky="w")
        self._selection_support = None
        self._selection_checking = False

        self.translation_description = ctk.CTkLabel(body, text="", font=ctk.CTkFont(size=11),
                                                    text_color=COLOR_DIM_TEXT, justify="left", anchor="w",
                                                    wraplength=CANVAS_WIDTH)
        self.translation_description.grid(row=3, column=0, padx=16, pady=(8, 14), sticky="w")

        self.mymemory_frame = self._build_mymemory_row(body, 4)
        self.offline_frame = self._build_offline_row(body, 4)
        self._build_tray_row(card, 2)
        self._show_engine()
        self._show_translation_options()

    def _build_tray_row(self, card, row):
        """The tray icon (shown also while translation is off: its menu has Quit)."""
        frame = ctk.CTkFrame(card, fg_color="transparent")
        frame.grid(row=row, column=0, padx=16, pady=(0, 14), sticky="ew")
        self.tray_var = ctk.BooleanVar(value=self.settings["tray_icon"])
        self.tray_switch = ctk.CTkSwitch(frame, text="Tray icon", variable=self.tray_var,
                                         command=lambda: self._update_settings(tray_icon=bool(self.tray_var.get())))
        self.tray_switch.grid(row=0, column=0, sticky="w")
        if tray.is_supported():
            note = "Left-click it for the translator (while translation is on); right-click for the menu and Quit."
        else:
            self.tray_switch.configure(state="disabled")
            note = "Needs tray support (PyGObject; reinstall with install.sh to add it)."
        ctk.CTkLabel(frame, text=note, font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT, justify="left",
                     anchor="w").grid(row=0, column=1, padx=(12, 0), sticky="w")
        self._build_shortcut_row(frame, 1)

    # Translator shortcut ------------------------------------------------- #
    def _build_shortcut_row(self, parent, row):
        """A desktop shortcut that opens (and closes) the translator window (system_shortcut)."""
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid(row=row, column=0, columnspan=2, pady=(10, 0), sticky="ew")
        frame.grid_columnconfigure(4, weight=1)
        ctk.CTkLabel(frame, text="Translator shortcut").grid(row=0, column=0, padx=(0, 10), sticky="w")
        self.shortcut_label = ctk.CTkLabel(frame, text="…", width=150, height=28, corner_radius=6,
                                           fg_color=("gray86", "gray20"), font=ctk.CTkFont(family="monospace", size=12))
        self.shortcut_label.grid(row=0, column=1, sticky="w")
        self.shortcut_set = ctk.CTkButton(frame, text="Set…", width=70, height=28, command=self._record_shortcut)
        self.shortcut_set.grid(row=0, column=2, padx=(8, 0), sticky="w")
        self.shortcut_remove = ctk.CTkButton(frame, text="Remove", width=70, height=28, fg_color="gray45",
                                             hover_color="gray35", command=self._remove_shortcut)
        self.shortcut_remove.grid(row=0, column=3, padx=(6, 0), sticky="w")
        self.shortcut_note = ctk.CTkLabel(frame, text="", font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT,
                                          justify="left", anchor="w", wraplength=560)
        self.shortcut_note.grid(row=1, column=0, columnspan=5, pady=(4, 0), sticky="w")
        self._shortcut = ""
        self._shortcut_job = None        # (thread, result) of a set/remove running in the background
        self._recording = False
        if not system_shortcut.is_available():
            self.shortcut_label.configure(text="—")
            for button in (self.shortcut_set, self.shortcut_remove):
                button.configure(state="disabled")
            self.shortcut_note.configure(text="Can't be set from here on this desktop. Add a custom shortcut in its "
                                              "keyboard settings with this command: "
                                              + system_shortcut.manual_command())
            return
        self._run_shortcut_job(system_shortcut.current)

    def _shortcut_hint(self):
        if system_shortcut.desktop() == "windows":
            return "Opens or closes the translator window. Use Ctrl and/or Alt with a key (Windows allows no Win key)."
        return ("Opens or closes the translator window. It's a desktop shortcut, so it works also when the "
                "notifier isn't running, and you can change it in the desktop's keyboard settings too.")

    def _show_shortcut(self, shortcut, error=None):
        self._shortcut = shortcut
        self.shortcut_label.configure(text=shortcut or "None")
        self.shortcut_set.configure(state="normal", text="Change…" if shortcut else "Set…")
        self.shortcut_remove.configure(state="normal" if shortcut else "disabled")
        if error:
            self.shortcut_note.configure(text=error, text_color=COLOR_ERROR)
        else:
            self.shortcut_note.configure(text=self._shortcut_hint(), text_color=COLOR_DIM_TEXT)

    def _run_shortcut_job(self, work, *args):
        """Run `work(*args)` (it talks to the desktop) in a thread; show the shortcut afterwards."""
        result = {}

        def run():
            try:
                result["value"] = work(*args)
            except system_shortcut.ShortcutError as e:
                result["error"] = str(e)
            except Exception as e:   # never leave the row stuck on "…"
                result["error"] = f"Could not change the shortcut: {e}"
            result["current"] = system_shortcut.current()

        for button in (self.shortcut_set, self.shortcut_remove):
            button.configure(state="disabled")
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self._shortcut_job = (thread, result)
        self.after(100, self._finish_shortcut_job)

    def _finish_shortcut_job(self):
        thread, result = self._shortcut_job
        if thread.is_alive():
            self.after(100, self._finish_shortcut_job)
            return
        self._shortcut_job = None
        self._show_shortcut(result.get("current", ""), result.get("error"))

    # Tk: X11 modifier bits; Alt is 0x20000 on Windows.
    _TK_MODIFIERS = (("Meta", 0x40), ("Ctrl", 0x4), ("Alt", 0x20000 if platform.system() == "Windows" else 0x8),
                     ("Shift", 0x1))
    _TK_MODIFIER_KEYS = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Meta_L", "Meta_R",
                         "Super_L", "Super_R", "ISO_Level3_Shift", "Caps_Lock", "Num_Lock", "Win_L", "Win_R"}

    def _record_shortcut(self):
        if self._recording:
            self._stop_recording("")
            return
        self._recording = True
        self.shortcut_label.configure(text="Press keys…")
        self.shortcut_set.configure(text="Cancel")
        self.shortcut_remove.configure(state="disabled")
        self.shortcut_note.configure(text="Press the shortcut, for example Meta+Shift+T. Esc cancels.",
                                     text_color=COLOR_DIM_TEXT)
        top = self.winfo_toplevel()
        self._record_binding = top.bind("<KeyPress>", self._on_record_key, add="+")
        top.focus_set()

    def _stop_recording(self, shortcut, error=None):
        self._recording = False
        self.winfo_toplevel().unbind("<KeyPress>", self._record_binding)
        if shortcut:
            self.shortcut_label.configure(text=shortcut)
            self._run_shortcut_job(system_shortcut.set_shortcut, shortcut)
        else:
            self._show_shortcut(self._shortcut, error)

    def _on_record_key(self, event):
        modifiers = {name for name, bit in self._TK_MODIFIERS if event.state & bit}
        if event.keysym in self._TK_MODIFIER_KEYS:
            # Show what is held so far.
            held = {"Shift": "Shift", "Control": "Ctrl", "Alt": "Alt", "Meta": "Meta", "Super": "Meta",
                    "Win": "Meta"}.get(event.keysym.split("_")[0])
            names = [m for m in system_shortcut.MODIFIER_ORDER if m in modifiers | ({held} if held else set())]
            self.shortcut_label.configure(text="+".join(names + ["…"]))
            return "break"
        if event.keysym == "Escape" and not modifiers:
            self._stop_recording("")
            return "break"
        key = self._record_key_name(event)
        try:
            shortcut = system_shortcut.format_shortcut(*system_shortcut.parse(
                system_shortcut.format_shortcut(modifiers, key)))
        except system_shortcut.ShortcutError as e:
            self._stop_recording("", str(e))
            return "break"
        self._stop_recording(shortcut)
        return "break"

    @staticmethod
    def _record_key_name(event):
        """The key's name as system_shortcut writes it. Digits come from the key position, so
        Shift+1 is "Shift+1" on every layout."""
        if platform.system() == "Windows":
            code = event.keycode            # virtual-key code
            if 0x30 <= code <= 0x39 or 0x41 <= code <= 0x5A:
                return chr(code)
            if 0x70 <= code <= 0x7B:
                return f"F{code - 0x6F}"
        elif 10 <= event.keycode <= 19:     # X11 keycodes of the digit row (1-9, 0)
            return str((event.keycode - 9) % 10)
        if event.keysym == "space":
            return "Space"
        return event.keysym.upper() if len(event.keysym) == 1 else event.keysym

    def _remove_shortcut(self):
        self._run_shortcut_job(system_shortcut.remove)

    def _on_engine_changed(self, engine):
        self._update_settings(translation_engine=engine)
        self._show_engine()
        self._on_layout_change()

    def _on_language_changed(self, **changes):
        self._update_settings(**changes)
        if self.settings["translation_engine"] == "offline":
            self._refresh_offline()
            self._on_layout_change()

    def _show_engine(self):
        """The description and the options of the chosen engine (online: MyMemory's email;
        offline: what is downloaded)."""
        command = " ".join(f'"{part}"' if " " in part else part for part in tray.translate_command())
        start = ("Select (or copy) text and press your keyboard shortcut for it: the translation is shown with a "
                 "Copy button. Nothing is read while you type. ")
        if self.settings["translation_engine"] == "offline":
            middle = "The text is translated on this computer and never sent anywhere. "
            self.mymemory_frame.grid_remove()
            self.offline_frame.grid()
            self.engine_note.configure(text="On this computer, after a one-time download")
            self._refresh_offline()
        else:
            middle = "The text is sent to Google Translate, or to MyMemory when Google refuses. "
            self.offline_frame.grid_remove()
            self.mymemory_frame.grid()
            self.engine_note.configure(text="Google Translate and MyMemory, free")
        self.translation_description.configure(text=f"{start}{middle}Command for the shortcut: {command}")

    def _on_translation_toggled(self):
        self._update_settings(translation_enabled=bool(self.translation_var.get()))
        self._show_translation_options()
        self._on_layout_change()

    def _show_translation_options(self):
        """The options while translation is on; a one-line note while it is off."""
        if self.translation_var.get():
            self.translation_off_note.grid_remove()
            self.translation_body.grid(row=1, column=0, sticky="ew")
            if self._selection_support is None and not self._selection_checking:
                self._selection_checking = True
                # Not daemon: the probe ends its watch process.
                threading.Thread(target=self._check_selection_support, daemon=False).start()
                self.after(200, self._show_selection_support)
        else:
            self.translation_body.grid_remove()
            self.translation_off_note.grid(row=1, column=0, padx=16, pady=(0, 14), sticky="w")

    def _build_mymemory_row(self, parent, row):
        """Optional email for MyMemory's higher free limit, and an estimate of what is left today."""
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid(row=row, column=0, padx=16, pady=(0, 14), sticky="ew")
        frame.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(frame, text="MyMemory email").grid(row=0, column=0, padx=(0, 8), sticky="w")
        self.email_entry = ctk.CTkEntry(frame, width=260, placeholder_text="optional, for 50,000 characters a day")
        if self.settings["mymemory_email"]:
            self.email_entry.insert(0, self.settings["mymemory_email"])
        self.email_entry.grid(row=0, column=1, sticky="w")
        self.email_entry.bind("<Return>", lambda _e: self._on_email_changed())
        self.email_entry.bind("<FocusOut>", lambda _e: self._on_email_changed())
        self.email_status = ctk.CTkLabel(frame, text="", font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT,
                                         anchor="w")
        self.email_status.grid(row=0, column=2, padx=(12, 0), sticky="w")
        ctk.CTkLabel(frame, text="MyMemory, used when Google refuses, translates 5,000 characters a day for free, "
                                 "or 50,000 with your email address (an account is optional; the address is sent to "
                                 "MyMemory with each request).",
                     font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT, justify="left", anchor="w",
                     wraplength=CANVAS_WIDTH).grid(row=1, column=0, columnspan=3, pady=(6, 0), sticky="w")
        links = ctk.CTkFrame(frame, fg_color="transparent")
        links.grid(row=2, column=0, columnspan=3, sticky="w")
        for column, (text, url) in enumerate((("How the limits work ↗", app_config.TRANSLATION_HELP_URL),
                                              ("Create a MyMemory account ↗", app_config.MYMEMORY_SIGNUP_URL))):
            link = ctk.CTkLabel(links, text=text, font=ctk.CTkFont(size=11, underline=True),
                                text_color=COLOR_LINK, cursor="hand2", anchor="w")
            link.grid(row=0, column=column, padx=(0, 18), sticky="w")
            link.bind("<Button-1>", lambda _e, url=url: webbrowser.open(url))
        self._show_mymemory_status()
        return frame

    # ------------------------------------------------------------------ #
    # Offline translation: download, progress, delete
    # ------------------------------------------------------------------ #
    def _build_offline_row(self, parent, row):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid(row=row, column=0, padx=16, pady=(0, 14), sticky="ew")
        frame.grid_columnconfigure(0, weight=1)
        self.offline_status = ctk.CTkLabel(frame, text="", justify="left", anchor="w", wraplength=CANVAS_WIDTH)
        self.offline_status.grid(row=0, column=0, sticky="w")
        self.offline_progress = ctk.CTkProgressBar(frame, width=CANVAS_WIDTH)
        self.offline_progress.set(0)
        self.offline_progress.grid(row=1, column=0, pady=(6, 0), sticky="w")
        self.offline_progress.grid_remove()
        buttons = ctk.CTkFrame(frame, fg_color="transparent")
        buttons.grid(row=2, column=0, pady=(8, 0), sticky="w")
        self.offline_download = ctk.CTkButton(buttons, text="Download", width=110, command=self._on_offline_download)
        self.offline_download.grid(row=0, column=0, padx=(0, 10))
        self.offline_cancel = ctk.CTkButton(buttons, text="Cancel", width=90, fg_color=("gray60", "gray30"),
                                            hover_color=("gray50", "gray40"), command=self._on_offline_cancel)
        self.offline_cancel.grid(row=0, column=1, padx=(0, 10))
        self.offline_delete = ctk.CTkButton(buttons, text="Delete offline files", width=150,
                                            fg_color=("gray60", "gray30"), hover_color=("gray50", "gray40"),
                                            command=self._on_offline_delete)
        self.offline_delete.grid(row=0, column=2)
        ctk.CTkLabel(frame, text="Models: OPUS-MT by the University of Helsinki (CC BY 4.0 or Apache 2.0), run with CTranslate2. "
                                 "They are downloaded from PyPI and this app's GitHub releases, and checked before "
                                 "use. Only the two languages above are downloaded; text in another language gives "
                                 "an error (it is not sent online instead).",
                     font=ctk.CTkFont(size=11), text_color=COLOR_DIM_TEXT, justify="left", anchor="w",
                     wraplength=CANVAS_WIDTH).grid(row=3, column=0, pady=(8, 0), sticky="w")
        link = ctk.CTkLabel(frame, text="About offline translation ↗", font=ctk.CTkFont(size=11, underline=True),
                            text_color=COLOR_LINK, cursor="hand2", anchor="w")
        link.grid(row=4, column=0, sticky="w")
        link.bind("<Button-1>", lambda _e: webbrowser.open(app_config.OFFLINE_HELP_URL))
        self._offline_cancel_event = None   # set while downloading
        self._offline_state = None          # progress / result of the worker thread
        self._offline_plan_for = None       # (target, alternative) whose download size is looked up
        self._offline_plans = {}            # (target, alternative) -> result of the lookup
        return frame

    def _languages(self):
        settings = app_config.load_settings()
        return settings["translate_to"], settings["translate_alt"]

    def _set_offline_buttons(self, download=False, cancel=False, delete=None):
        if delete is None:
            delete = os.path.isdir(offline_translator.data_dir())
        for button, shown in ((self.offline_download, download), (self.offline_cancel, cancel),
                              (self.offline_delete, delete)):
            if shown:
                button.grid()
            else:
                button.grid_remove()

    def _show_offline_status(self, text, error=False):
        self.offline_status.configure(text=text, text_color=COLOR_ERROR if error else ("gray10", "gray90"))

    def _refresh_offline(self):
        """What is downloaded for the chosen languages; otherwise how much there is to download
        (looked up in the background: it needs the network)."""
        if self._offline_cancel_event is not None:
            return  # downloading: the progress is shown
        target, alternative = self._languages()
        self.offline_progress.grid_remove()
        if offline_translator.needed_models(target, alternative) is None:
            self._show_offline_status(offline_translator.unavailable_message(target, alternative), error=True)
            self._set_offline_buttons()
            return
        if offline_translator.ready(target, alternative):
            used = offline_translator.downloaded_size()
            self._show_offline_status(f"Ready: {offline_translator.language_name(target)} ↔ "
                                      f"{offline_translator.language_name(alternative)} works without the "
                                      f"internet ({_megabytes(used)} on this computer).")
            self._set_offline_buttons()
            return
        self._show_offline_status("Not downloaded yet. Checking the download size...")
        self._set_offline_buttons(download=True)
        self._offline_plan_for = (target, alternative)
        self._offline_plans.pop((target, alternative), None)
        threading.Thread(target=self._lookup_offline_plan, args=(target, alternative), daemon=True).start()
        self.after(OFFLINE_POLL_MS, self._show_offline_plan)

    def _lookup_offline_plan(self, target, alternative):
        """Worker thread: Tk is only used from the main thread, which polls the result."""
        try:
            result = ("plan", offline_translator.download_plan(target, alternative))
        except offline_translator.OfflineError as e:
            result = ("error", str(e))
        self._offline_plans[(target, alternative)] = result

    def _show_offline_plan(self):
        if not self.winfo_exists() or self._offline_cancel_event:
            return
        result = self._offline_plans.get(self._offline_plan_for)
        if result is None:
            self.after(OFFLINE_POLL_MS, self._show_offline_plan)
            return
        kind, value = result
        if kind == "error":
            self._show_offline_status(f"Not downloaded yet. {value}", error=True)
            return
        models = [label for label, _, _ in value if label != "Translation engine"]
        parts = []
        if len(models) < len(value):
            parts.append("the translation engine (once)")
        if models:
            parts.append(f"{len(models)} model{'s' if len(models) > 1 else ''}")
        self._show_offline_status(f"Not downloaded yet: {' and '.join(parts)}, "
                                  f"{_megabytes(sum(size for _, size, _ in value))} to download.")

    def _on_offline_download(self):
        target, alternative = self._languages()
        self._offline_cancel_event = threading.Event()
        self._offline_state = ("progress", 0, 0, "")
        self.offline_progress.set(0)
        self.offline_progress.grid()
        self._set_offline_buttons(cancel=True, delete=False)
        self._show_offline_status("Starting the download...")
        threading.Thread(target=self._download_offline, args=(target, alternative, self._offline_cancel_event),
                         daemon=True).start()
        self.after(OFFLINE_POLL_MS, self._poll_offline_download)
        self._on_layout_change()

    def _download_offline(self, target, alternative, cancel):
        def progress(done, total, label):
            self._offline_state = ("progress", done, total, label)
        try:
            offline_translator.download(target, alternative, progress, cancel)
            self._offline_state = ("done",)
        except offline_translator.Cancelled:
            self._offline_state = ("cancelled",)
        except offline_translator.OfflineError as e:
            self._offline_state = ("error", str(e))
        except Exception as e:  # noqa: BLE001 - shown instead of a silent stop
            self._offline_state = ("error", f"{type(e).__name__}: {e}")

    def _poll_offline_download(self):
        if not self.winfo_exists():
            return
        state = self._offline_state
        if state[0] == "progress":
            _, done, total, label = state
            if total:
                self.offline_progress.set(done / total)
                what = ("the translation engine" if label == "Translation engine"
                        else offline_translator.model_label(label))
                self._show_offline_status(f"Downloading {what}... {_megabytes(done)} of {_megabytes(total)}")
            self.after(OFFLINE_POLL_MS, self._poll_offline_download)
            return
        self._offline_cancel_event = None
        self.offline_progress.grid_remove()
        if state[0] == "error":
            self._show_offline_status(f"Download failed: {state[1]}", error=True)
            self._set_offline_buttons(download=True)
        else:
            self._refresh_offline()
        self._on_layout_change()

    def _on_offline_cancel(self):
        if self._offline_cancel_event is not None:
            self._offline_cancel_event.set()
            self._show_offline_status("Cancelling...")

    def _on_offline_delete(self):
        offline_translator.delete_all()
        self._refresh_offline()
        self._on_layout_change()

    def _on_email_changed(self):
        email = self.email_entry.get().strip()
        if email and not translator.EMAIL_PATTERN.match(email):
            self.email_status.configure(text="Not a valid email address", text_color=COLOR_ERROR)
            return
        if email != app_config.load_settings()["mymemory_email"]:
            self._update_settings(mymemory_email=email)
        self._show_mymemory_status()

    def _show_mymemory_status(self):
        """Left today (estimate), refreshed every minute while the menu is open."""
        if not self.winfo_exists():
            return
        status = translator.mymemory_status(app_config.load_settings())
        self.email_status.configure(text=status[:1].upper() + status[1:], text_color=COLOR_DIM_TEXT)
        if getattr(self, "_mymemory_job", None):
            self.after_cancel(self._mymemory_job)
        self._mymemory_job = self.after(60000, self._show_mymemory_status)

    def _check_selection_support(self):
        from ui import selection_button
        self._selection_support = selection_button.support()

    def _show_selection_support(self):
        if self._selection_support is None:
            self.after(200, self._show_selection_support)
            return
        supported, reason = self._selection_support
        if supported:
            self.selection_switch.configure(state="normal")
            self.style_button.configure(state="normal")
            self.selection_note.configure(text="")
        else:
            self.selection_note.configure(text=f"Not available: {reason}.")

    # ------------------------------------------------------------------ #
    # State helpers
    # ------------------------------------------------------------------ #
    def _update_settings(self, **changes):
        # Re-read first so values changed elsewhere (e.g. auto_update) are not overwritten.
        self.settings = app_config.load_settings()
        self.settings.update(changes)
        try:
            app_config.save_settings(self.settings)
        except OSError as e:
            app_config.log("could not save settings:", e)

    def _palette(self):
        return PALETTES.get(self.settings.get("theme"), PALETTES["dark"])

    def _popup_size(self):
        scaling = ctk.ScalingTracker.get_window_scaling(self.winfo_toplevel())
        return round(position.POPUP_WIDTH * scaling), round(position.POPUP_HEIGHT * scaling)

    def _active_mode(self):
        return self.settings.get("screen_mode") == "active"

    def _ticked(self):
        """Connected monitors ticked in the screen list."""
        return position.find_monitors(self.monitors, position.selected_names(self.settings))

    def _selected(self):
        """Monitors the popup can appear on: the ticked ones, or any screen in active mode."""
        return list(self.monitors) if self._active_mode() else self._ticked()

    def _anchor_monitor(self):
        """The selected monitor whose offset is shown/edited (the dragged one while dragging)."""
        selected = self._selected()
        if self._anchor is not None and any(self._anchor is m for m in selected):
            return self._anchor
        return selected[0] if selected else None

    def _current_offset(self):
        monitor = self._anchor_monitor()
        return position.resolve_offset(self.settings, monitor, self._popup_size()) if monitor else (0, 0)

    @staticmethod
    def _names_for(monitor):
        """Settings names that refer to this monitor ("" also means the primary monitor)."""
        names = {monitor.name}
        if getattr(monitor, "is_primary", False):
            names.add("")
        return names

    def _set_position(self, monitor, x, y, save=True):
        """Store a new popup position (offset from the monitor centre, same on every screen)."""
        if self.settings["lock_x"]:
            x = 0
        if self.settings["lock_y"]:
            y = 0
        x, y = position.clamp_offset(monitor, x, y, self._popup_size())
        changes = dict(monitors=list(self.settings["monitors"]), custom_position=True, position_x=x, position_y=y)
        if save:
            self._update_settings(**changes)
        else:
            self.settings.update(changes)
        self._sync_widgets()

    # ------------------------------------------------------------------ #
    # Monitors and drawing
    # ------------------------------------------------------------------ #
    def _refresh_monitors(self):
        self.monitors = position.list_monitors()
        self._anchor = None
        for child in self.screens_frame.winfo_children():
            child.destroy()
        self.screen_vars = []
        for index, monitor in enumerate(self.monitors):
            var = ctk.BooleanVar()
            ctk.CTkCheckBox(self.screens_frame, text=position.monitor_label(monitor), variable=var,
                            command=lambda m=monitor, v=var: self._on_screen_toggled(m, v)
                            ).grid(row=index // SCREENS_PER_ROW, column=index % SCREENS_PER_ROW,
                                   padx=(0, 18), pady=3, sticky="w")
            self.screen_vars.append((monitor, var))
        # Canvas as tall as the monitor arrangement needs at full width.
        if self.monitors:
            width = max(m.x + m.width for m in self.monitors) - min(m.x for m in self.monitors)
            height = max(m.y + m.height for m in self.monitors) - min(m.y for m in self.monitors)
            wanted = (CANVAS_WIDTH - 2 * CANVAS_PADDING) * height / width + 2 * CANVAS_PADDING
            self.canvas_height = int(max(CANVAS_MIN_HEIGHT, min(CANVAS_MAX_HEIGHT, wanted)))
            self.canvas.configure(height=self.canvas_height)
        self._sync_widgets()
        self._on_layout_change()

    def _layout(self):
        """Scale and origin that fit all monitors into the canvas."""
        left = min(m.x for m in self.monitors)
        top = min(m.y for m in self.monitors)
        right = max(m.x + m.width for m in self.monitors)
        bottom = max(m.y + m.height for m in self.monitors)
        scale = min((CANVAS_WIDTH - 2 * CANVAS_PADDING) / (right - left),
                    (self.canvas_height - 2 * CANVAS_PADDING) / (bottom - top))
        ox = (CANVAS_WIDTH - (right - left) * scale) / 2 - left * scale
        oy = (self.canvas_height - (bottom - top) * scale) / 2 - top * scale
        return scale, ox, oy

    def _to_canvas(self, sx, sy):
        scale, ox, oy = self._layout()
        return ox + sx * scale, oy + sy * scale

    def _to_screen(self, cx, cy):
        scale, ox, oy = self._layout()
        return (cx - ox) / scale, (cy - oy) / scale

    def _monitor_at(self, sx, sy):
        for m in self.monitors:
            if m.x <= sx < m.x + m.width and m.y <= sy < m.y + m.height:
                return m
        return None

    def _box(self, monitor):
        """Screen rectangle (left, top, width, height) of the popup on a monitor."""
        w, h = self._popup_size()
        x, y = position.resolve_offset(self.settings, monitor, (w, h))
        left, top = position.offset_to_screen(monitor, x, y, (w, h))
        return left, top, w, h

    def _rounded_rect(self, x0, y0, x1, y1, radius, **options):
        """A rectangle with rounded corners on the canvas (a smoothed polygon)."""
        radius = max(0, min(radius, (x1 - x0) / 2, (y1 - y0) / 2))
        # Doubled points keep the edges straight; the corner points become the curves.
        points = [x0 + radius, y0, x0 + radius, y0, x1 - radius, y0, x1 - radius, y0, x1, y0,
                  x1, y0 + radius, x1, y0 + radius, x1, y1 - radius, x1, y1 - radius, x1, y1,
                  x1 - radius, y1, x1 - radius, y1, x0 + radius, y1, x0 + radius, y1, x0, y1,
                  x0, y1 - radius, x0, y1 - radius, x0, y0 + radius, x0, y0 + radius, x0, y0]
        return self.canvas.create_polygon(points, smooth=True, **options)

    def _redraw(self):
        c = self.canvas
        pal = self._palette()
        c.configure(bg=pal["bg"])
        c.delete("all")
        if not self.monitors:
            c.create_text(CANVAS_WIDTH / 2, self.canvas_height / 2, text="No screens detected", fill=pal["text"])
            return
        selected = self._selected()
        for m in self.monitors:
            x0, y0 = self._to_canvas(m.x, m.y)
            x1, y1 = self._to_canvas(m.x + m.width, m.y + m.height)
            is_selected = any(m is s for s in selected)
            self._rounded_rect(x0 + 1, y0 + 1, x1 - 1, y1 - 1, MONITOR_RADIUS,
                               fill=pal["selected"] if is_selected else pal["monitor"],
                               outline=COLOR_ACCENT if is_selected else pal["border"], width=2 if is_selected else 1)
            c.create_text((x0 + x1) / 2, y0 + 12, fill=pal["text"], font=("TkDefaultFont", 9),
                          text=position.display_name(m) + ("  ★" if getattr(m, "is_primary", False) else ""))
            if not is_selected:
                continue
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            c.create_line(cx, y0 + 22, cx, y1 - 4, fill=pal["center"], dash=(3, 3))
            c.create_line(x0 + 4, cy, x1 - 4, cy, fill=pal["center"], dash=(3, 3))

            # The popup box on this monitor
            left, top, w, h = self._box(m)
            bx0, by0 = self._to_canvas(left, top)
            bx1, by1 = self._to_canvas(left + w, top + h)
            # Keep it grabbable on very large layouts.
            if bx1 - bx0 < 10:
                mx = (bx0 + bx1) / 2
                bx0, bx1 = mx - 5, mx + 5
            if by1 - by0 < 8:
                my = (by0 + by1) / 2
                by0, by1 = my - 4, my + 4
            self._rounded_rect(bx0, by0, bx1, by1, 3, fill=COLOR_ACCENT, outline="white", width=1, tags="popup")

    def _sync_widgets(self):
        """Update every widget from self.settings."""
        active_mode = self._active_mode()
        self.mode_button.set(MODE_LABELS["active" if active_mode else "selected"])
        ticked = self._ticked()
        for monitor, var in self.screen_vars:
            var.set(any(monitor is s for s in ticked))
        # The screen list only applies to "Selected screens".
        for checkbox in self.screens_frame.winfo_children():
            checkbox.configure(state="disabled" if active_mode else "normal")
        self._update_active_status()

        x, y = self._current_offset()
        for axis, value, locked in (("x", x, self.settings["lock_x"]), ("y", y, self.settings["lock_y"])):
            entry = self.entries[axis]
            entry.configure(state="normal")
            entry.delete(0, "end")
            entry.insert(0, str(value))
            entry.configure(state="disabled" if locked else "normal")
        self.readout.configure(text=f"({x}, {y})")
        self._redraw()

    def _show_hint(self, text):
        if text:
            self.screens_hint.configure(text=text)
            self.screens_hint.grid(row=7, column=0, padx=16, sticky="w")
            self.after(3000, lambda: self.screens_hint.grid_remove())
        else:
            self.screens_hint.grid_remove()

    # ------------------------------------------------------------------ #
    # Events
    # ------------------------------------------------------------------ #
    def _update_active_status(self, schedule=False):
        """Show which screen is active right now (refreshed every second in active mode)."""
        if self._status_job is not None:
            self.after_cancel(self._status_job)
            self._status_job = None
        if not self._active_mode():
            self.active_status.configure(text="")
            return
        if self.winfo_ismapped() or not schedule:
            name, method = active_screen.detect(self.monitors, self)
            if name:
                shown = next((position.display_name(m) for m in self.monitors if m.name == name), name)
                self.active_status.configure(text=f"Now: {shown}  (detected via {method})", text_color=COLOR_DIM_TEXT)
            else:
                self.active_status.configure(
                    text="Your desktop doesn't tell apps which screen is active,\n"
                         "so the popup is shown on the primary screen.", text_color=COLOR_WARNING)
        self._status_job = self.after(ACTIVE_STATUS_MS, lambda: self._update_active_status(schedule=True))

    def _on_theme_changed(self, label):
        theme = next(key for key, text in THEME_LABELS.items() if text == label)
        self._update_settings(theme=theme)
        ctk.set_appearance_mode(theme)  # the whole menu window; the notifier follows the setting
        self._redraw()

    def _set_general_note(self, text):
        if text:
            self.general_note.configure(text=text)
            self.general_note.grid(row=1, column=0, columnspan=6, pady=(6, 0), sticky="w")
        else:
            self.general_note.grid_remove()

    def _on_autostart_changed(self):
        wanted = bool(self.autostart_var.get())
        try:
            autostart.set_enabled(wanted)
            self._set_general_note("")
        except (OSError, RuntimeError, subprocess.SubprocessError) as e:
            self.autostart_var.set(not wanted)
            self._set_general_note(f"Could not change Start at login: {e}")

    def _on_sound_changed(self):
        enabled = bool(self.sound_var.get())
        self._update_settings(play_sound=enabled)
        if enabled:
            sound.play(True)  # let the user hear what it sounds like

    def _on_sound_preview(self):
        """Play the "on" sound, then the "off" sound."""
        sound.play(True)
        self.after(450, lambda: sound.play(False))

    def _on_mode_changed(self, label):
        mode = next(key for key, text in MODE_LABELS.items() if text == label)
        self._update_settings(screen_mode=mode)
        self._anchor = None
        self._sync_widgets()

    def _on_screen_toggled(self, monitor, var):
        names = list(self.settings["monitors"])
        if var.get():
            # The primary monitor is stored as "" so it keeps following the primary screen.
            names.append("" if getattr(monitor, "is_primary", False) else monitor.name)
        else:
            remaining = [n for n in names if n not in self._names_for(monitor)]
            connected = [n for n in remaining
                         if (n == "" and self.monitors) or any(m.name == n for m in self.monitors)]
            if not connected:
                var.set(True)
                self._show_hint("At least one screen must stay selected.")
                return
            names = remaining
        self._update_settings(monitors=list(dict.fromkeys(names)))
        self._show_hint("")
        self._sync_widgets()

    def _on_drag_start(self, event):
        self.canvas.focus_set()  # so the arrow keys move the boxes (not a text field cursor)
        if not self.monitors:
            return
        sx, sy = self._to_screen(event.x, event.y)
        selected = self._selected()
        # Grabbing a box keeps the grab point under the pointer.
        for monitor in selected:
            left, top, w, h = self._box(monitor)
            if left <= sx <= left + w and top <= sy <= top + h:
                self._anchor = monitor
                self._drag = (sx - (left + w / 2), sy - (top + h / 2))
                return
        # Clicking elsewhere on a selected screen centres its box there.
        under = self._monitor_at(sx, sy)
        if under is not None and any(under is m for m in selected):
            self._anchor = under
            self._drag = (0, 0)
            self._on_drag_move(event)

    def _on_drag_move(self, event):
        if self._drag is None:
            return
        anchor = self._anchor_monitor()
        sx, sy = self._to_screen(event.x, event.y)
        target = self._monitor_at(sx, sy) or anchor
        if not any(target is m for m in self._selected()):
            # Dropped on a screen that is not selected: move this box's screen there.
            names = [n for n in self.settings["monitors"] if n not in self._names_for(anchor)]
            names.append(target.name)
            self.settings["monitors"] = list(dict.fromkeys(names))
        self._anchor = target
        cx, cy = sx - self._drag[0], sy - self._drag[1]
        x = cx - (target.x + target.width / 2)
        y = cy - (target.y + target.height / 2)
        snap = SNAP_DISTANCE / self._layout()[0]
        x = 0 if abs(x) < snap else x
        y = 0 if abs(y) < snap else y
        self._set_position(target, round(x), round(y), save=False)

    def _on_drag_end(self, _event):
        if self._drag is None:
            return
        self._drag = None
        x, y = self._current_offset()
        self._set_position(self._anchor_monitor(), x, y)

    def _on_nudge(self, event, dx, dy):
        # Only while the Settings tab is shown, and not while a text field is being edited.
        if not self.winfo_ismapped() or isinstance(self.focus_get(), tkinter.Entry) \
                or self._anchor_monitor() is None:
            return
        step = 10 if event.state & 0x0001 else 1  # Shift held
        x, y = self._current_offset()
        self._set_position(self._anchor_monitor(), x + dx * step, y + dy * step)

    def _on_lock_changed(self):
        x, y = self._current_offset()
        self.settings["lock_x"] = bool(self.lock_x_var.get())
        self.settings["lock_y"] = bool(self.lock_y_var.get())
        self._update_settings(lock_x=self.settings["lock_x"], lock_y=self.settings["lock_y"])
        if self._anchor_monitor() is not None:
            self._set_position(self._anchor_monitor(), x, y)

    def _on_entry_changed(self):
        monitor = self._anchor_monitor()
        if monitor is None:
            return
        current = self._current_offset()
        try:
            x = int(self.entries["x"].get().strip() or 0)
            y = int(self.entries["y"].get().strip() or 0)
        except ValueError:
            self._sync_widgets()  # invalid input: show the stored values again
            return
        if (x, y) != current:
            self._set_position(monitor, x, y)

    def _on_reset(self):
        defaults = copy.deepcopy(app_config.DEFAULT_SETTINGS)
        keys = ("monitors", "screen_mode", "custom_position", "position_x", "position_y", "lock_x", "lock_y")
        self._update_settings(**{k: defaults[k] for k in keys})
        self.lock_x_var.set(defaults["lock_x"])
        self.lock_y_var.set(defaults["lock_y"])
        self._anchor = None
        self._sync_widgets()

    def _on_test(self):
        """Show a sample popup at the chosen position on every screen it would appear on now."""
        self._close_preview()
        colours = POPUP_THEMES.get(self.settings.get("theme"), POPUP_THEMES["dark"])
        icon = os.path.join(app_config.APP_DIR, "icons", "final", colours["iconPath"], "open", "caps-lock-finally.png")
        active = active_screen.detect(self.monitors, self)[0] if self._active_mode() else None
        for left, top in position.popup_origins(self.settings, self.monitors, self._popup_size(), active):
            preview = ctk.CTkToplevel(self)
            preview.overrideredirect(True)
            preview.geometry(f"{position.POPUP_WIDTH}x{position.POPUP_HEIGHT}+{left}+{top}")
            preview.configure(fg_color=colours["bg"])
            try:
                image = ctk.CTkImage(dark_image=Image.open(icon), size=(100, 100))
                ctk.CTkLabel(preview, text="", image=image).pack(expand=True, fill="both", padx=5, pady=5)
            except OSError:
                ctk.CTkLabel(preview, text="Preview").pack(expand=True, fill="both")
            preview.attributes("-topmost", True)
            self._previews.append(preview)
        if self._previews:
            self._preview_job = self.after(PREVIEW_MS, self._close_preview)

    def _close_preview(self):
        if self._preview_job is not None:
            self.after_cancel(self._preview_job)
            self._preview_job = None
        for preview in self._previews:
            if preview.winfo_exists():
                preview.destroy()
        self._previews = []


def _megabytes(size):
    return f"{size / 1e6:,.0f} MB" if size >= 1e6 else f"{size / 1e6:.1f} MB"

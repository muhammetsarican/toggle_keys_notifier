import os
import tkinter

import customtkinter as ctk
from PIL import Image, ImageTk

import app_config
from ui import position

PRIMARY_LABEL = "Primary monitor"
CANVAS_WIDTH = 640
CANVAS_MIN_HEIGHT = 140
CANVAS_MAX_HEIGHT = 300
CANVAS_PADDING = 14
# Dragging within this many canvas pixels of a centre line snaps to it.
SNAP_DISTANCE = 3
PREVIEW_MS = 2500

COLOR_MONITOR = "#3a3a3a"
COLOR_MONITOR_SELECTED = "#4a4a4a"
COLOR_BORDER = "#5c5c5c"
COLOR_ACCENT = "#1f6aa5"
COLOR_CENTER_LINE = "#7a7a7a"
COLOR_TEXT = "#c8c8c8"


class SettingsWindow(ctk.CTk):
    """Settings page: notification switches per toggle key and the popup position."""

    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")

        self.title("Toggle Keys Notifier Settings")
        self.resizable(False, False)
        self._set_icon()

        self.settings = app_config.load_settings()
        self.vars = {}
        self.monitors = []
        self._drag = None
        self._preview = None

        self.grid_columnconfigure(0, weight=1)
        self._build_key_section()
        self._build_position_section()
        self._refresh_monitors()

    # ------------------------------------------------------------------ #
    # Layout
    # ------------------------------------------------------------------ #
    def _section_title(self, text, row, top=20):
        ctk.CTkLabel(self, text=text, font=ctk.CTkFont(size=16, weight="bold"), anchor="w"
                     ).grid(row=row, column=0, padx=20, pady=(top, 6), sticky="ew")

    def _build_key_section(self):
        self._section_title("Show notification for", 0)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=1, column=0, padx=20, sticky="ew")
        for column, (name, label) in enumerate(app_config.KEY_LABELS.items()):
            var = ctk.BooleanVar(value=self.settings[name])
            self.vars[name] = var
            ctk.CTkSwitch(row, text=label, variable=var, onvalue=True, offvalue=False,
                          command=lambda n=name: self._update_settings(**{n: bool(self.vars[n].get())}),
                          font=ctk.CTkFont(size=14)).grid(row=0, column=column, padx=(0, 24), pady=4, sticky="w")

    def _build_position_section(self):
        self._section_title("Position", 2)

        # Screen selection
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=3, column=0, padx=20, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(top, text="Screen").grid(row=0, column=0, padx=(0, 10))
        self.monitor_menu = ctk.CTkOptionMenu(top, values=[PRIMARY_LABEL], command=self._on_monitor_selected,
                                              dynamic_resizing=False)
        self.monitor_menu.grid(row=0, column=1, sticky="ew")
        ctk.CTkButton(top, text="⟳", width=32, command=self._refresh_monitors).grid(row=0, column=2, padx=(8, 0))

        # Monitor map with the draggable popup
        self.canvas_height = CANVAS_MIN_HEIGHT
        self.canvas = ctk.CTkCanvas(self, width=CANVAS_WIDTH, height=self.canvas_height, bg="#242424",
                                    highlightthickness=0, cursor="fleur")
        self.canvas.grid(row=4, column=0, padx=20, pady=(10, 4))
        self.canvas.bind("<ButtonPress-1>", self._on_drag_start)
        self.canvas.bind("<B1-Motion>", self._on_drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._on_drag_end)
        ctk.CTkLabel(self, text="Drag the blue box, or move it with the arrow keys (Shift = 10 px).\n"
                                "Positions are measured from the centre of the screen (x → right, y → down).",
                     font=ctk.CTkFont(size=11), text_color="gray70", justify="left"
                     ).grid(row=5, column=0, padx=20, sticky="w")
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.bind(f"<KeyPress-{key}>", lambda e, dx=dx, dy=dy: self._on_nudge(e, dx, dy))

        # Locks, exact values and readout
        controls = ctk.CTkFrame(self, fg_color="transparent")
        controls.grid(row=6, column=0, padx=20, pady=(10, 0), sticky="ew")
        self.lock_x_var = ctk.BooleanVar(value=self.settings["lock_x"])
        self.lock_y_var = ctk.BooleanVar(value=self.settings["lock_y"])
        ctk.CTkSwitch(controls, text="Lock X to centre", variable=self.lock_x_var,
                      command=self._on_lock_changed).grid(row=0, column=0, padx=(0, 20), sticky="w")
        ctk.CTkSwitch(controls, text="Lock Y to centre", variable=self.lock_y_var,
                      command=self._on_lock_changed).grid(row=0, column=1, sticky="w")

        values = ctk.CTkFrame(self, fg_color="transparent")
        values.grid(row=7, column=0, padx=20, pady=(10, 0), sticky="ew")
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

        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.grid(row=8, column=0, padx=20, pady=(16, 20), sticky="ew")
        buttons.grid_columnconfigure(0, weight=1)
        ctk.CTkButton(buttons, text="Reset", width=90, fg_color="gray30", hover_color="gray40",
                      command=self._on_reset).grid(row=0, column=1, padx=(0, 10))
        ctk.CTkButton(buttons, text="Test", width=90, command=self._on_test).grid(row=0, column=2)

    def _set_icon(self):
        path = os.path.join(app_config.APP_DIR, "icons", "final", "light", "default.png")
        try:
            self._icon = ImageTk.PhotoImage(Image.open(path))
            self.iconphoto(True, self._icon)
        except Exception:
            pass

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

    def _popup_size(self):
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        return round(position.POPUP_WIDTH * scaling), round(position.POPUP_HEIGHT * scaling)

    def _current_monitor(self):
        return position.find_monitor(self.monitors, self.settings["monitor"])

    def _current_offset(self):
        monitor = self._current_monitor()
        return position.resolve_offset(self.settings, monitor, self._popup_size()) if monitor else (0, 0)

    def _set_position(self, monitor, x, y, save=True):
        """Store a new popup position (offset from the monitor centre)."""
        if self.settings["lock_x"]:
            x = 0
        if self.settings["lock_y"]:
            y = 0
        x, y = position.clamp_offset(monitor, x, y, self._popup_size())
        # Keep following the primary monitor unless another monitor was chosen.
        name = "" if monitor is self._current_monitor() and not self.settings["monitor"] else monitor.name
        changes = dict(monitor=name, custom_position=True, position_x=x, position_y=y)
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
        self._labels = {PRIMARY_LABEL: ""}
        for m in self.monitors:
            self._labels[position.monitor_label(m)] = m.name
        self.monitor_menu.configure(values=list(self._labels))
        # Canvas as tall as the monitor arrangement needs at full width.
        if self.monitors:
            width = max(m.x + m.width for m in self.monitors) - min(m.x for m in self.monitors)
            height = max(m.y + m.height for m in self.monitors) - min(m.y for m in self.monitors)
            wanted = (CANVAS_WIDTH - 2 * CANVAS_PADDING) * height / width + 2 * CANVAS_PADDING
            self.canvas_height = int(max(CANVAS_MIN_HEIGHT, min(CANVAS_MAX_HEIGHT, wanted)))
            self.canvas.configure(height=self.canvas_height)
        self._sync_widgets()
        self._fit_window()

    def _fit_window(self):
        """CustomTkinter starts windows at a fixed default size; size this one to its contents."""
        self.update_idletasks()
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        self.geometry(f"{round(self.winfo_reqwidth() / scaling)}x{round(self.winfo_reqheight() / scaling)}")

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

    def _redraw(self):
        c = self.canvas
        c.delete("all")
        if not self.monitors:
            c.create_text(CANVAS_WIDTH / 2, self.canvas_height / 2, text="No screens detected", fill=COLOR_TEXT)
            return
        current = self._current_monitor()
        for m in self.monitors:
            x0, y0 = self._to_canvas(m.x, m.y)
            x1, y1 = self._to_canvas(m.x + m.width, m.y + m.height)
            selected = m is current
            c.create_rectangle(x0 + 1, y0 + 1, x1 - 1, y1 - 1,
                               fill=COLOR_MONITOR_SELECTED if selected else COLOR_MONITOR,
                               outline=COLOR_ACCENT if selected else COLOR_BORDER, width=2 if selected else 1)
            c.create_text((x0 + x1) / 2, y0 + 12, fill=COLOR_TEXT, font=("TkDefaultFont", 9),
                          text=m.name + ("  ★" if getattr(m, "is_primary", False) else ""))
            if selected:
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                c.create_line(cx, y0 + 22, cx, y1 - 4, fill=COLOR_CENTER_LINE, dash=(3, 3))
                c.create_line(x0 + 4, cy, x1 - 4, cy, fill=COLOR_CENTER_LINE, dash=(3, 3))

        # The popup box
        x, y = self._current_offset()
        w, h = self._popup_size()
        left, top = position.offset_to_screen(current, x, y, (w, h))
        x0, y0 = self._to_canvas(left, top)
        x1, y1 = self._to_canvas(left + w, top + h)
        # Keep it grabbable on very large layouts.
        if x1 - x0 < 10:
            mx = (x0 + x1) / 2
            x0, x1 = mx - 5, mx + 5
        if y1 - y0 < 8:
            my = (y0 + y1) / 2
            y0, y1 = my - 4, my + 4
        c.create_rectangle(x0, y0, x1, y1, fill=COLOR_ACCENT, outline="white", width=1, tags="popup")

    def _sync_widgets(self):
        """Update every widget from self.settings."""
        current = self._current_monitor()
        label = PRIMARY_LABEL
        if self.settings["monitor"] and current is not None and current.name == self.settings["monitor"]:
            label = position.monitor_label(current)
        self.monitor_menu.set(label)

        x, y = self._current_offset()
        for axis, value, locked in (("x", x, self.settings["lock_x"]), ("y", y, self.settings["lock_y"])):
            entry = self.entries[axis]
            entry.configure(state="normal")
            entry.delete(0, "end")
            entry.insert(0, str(value))
            entry.configure(state="disabled" if locked else "normal")
        self.readout.configure(text=f"({x}, {y})")
        self._redraw()

    # ------------------------------------------------------------------ #
    # Events
    # ------------------------------------------------------------------ #
    def _on_monitor_selected(self, label):
        monitor = position.find_monitor(self.monitors, self._labels.get(label, ""))
        if monitor is None:
            return
        x, y = self._current_offset()
        self.settings["monitor"] = self._labels.get(label, "")
        self._set_position(monitor, x, y)

    def _on_drag_start(self, event):
        self.canvas.focus_set()  # so the arrow keys move the box (not a text field cursor)
        if not self.monitors:
            return
        x, y = self._current_offset()
        left, top = position.offset_to_screen(self._current_monitor(), x, y, self._popup_size())
        w, h = self._popup_size()
        sx, sy = self._to_screen(event.x, event.y)
        inside = left <= sx <= left + w and top <= sy <= top + h
        # Grabbing the box keeps the grab point under the pointer; clicking elsewhere centres it there.
        self._drag = (sx - (left + w / 2), sy - (top + h / 2)) if inside else (0, 0)
        self._on_drag_move(event)

    def _on_drag_move(self, event):
        if self._drag is None:
            return
        sx, sy = self._to_screen(event.x, event.y)
        monitor = self._monitor_at(sx, sy) or self._current_monitor()
        cx, cy = sx - self._drag[0], sy - self._drag[1]
        x = cx - (monitor.x + monitor.width / 2)
        y = cy - (monitor.y + monitor.height / 2)
        snap = SNAP_DISTANCE / self._layout()[0]
        x = 0 if abs(x) < snap else x
        y = 0 if abs(y) < snap else y
        if monitor is not self._current_monitor():
            self.settings["monitor"] = monitor.name
        self._set_position(monitor, round(x), round(y), save=False)

    def _on_drag_end(self, _event):
        if self._drag is None:
            return
        self._drag = None
        x, y = self._current_offset()
        self._set_position(self._current_monitor(), x, y)

    def _on_nudge(self, event, dx, dy):
        # Leave the arrow keys to the text fields while one of them is being edited.
        if isinstance(self.focus_get(), tkinter.Entry) or self._current_monitor() is None:
            return
        step = 10 if event.state & 0x0001 else 1  # Shift held
        x, y = self._current_offset()
        self._set_position(self._current_monitor(), x + dx * step, y + dy * step)

    def _on_lock_changed(self):
        x, y = self._current_offset()
        self.settings["lock_x"] = bool(self.lock_x_var.get())
        self.settings["lock_y"] = bool(self.lock_y_var.get())
        self._update_settings(lock_x=self.settings["lock_x"], lock_y=self.settings["lock_y"])
        if self._current_monitor() is not None:
            self._set_position(self._current_monitor(), x, y)

    def _on_entry_changed(self):
        monitor = self._current_monitor()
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
        defaults = app_config.DEFAULT_SETTINGS
        keys = ("monitor", "custom_position", "position_x", "position_y", "lock_x", "lock_y")
        self._update_settings(**{k: defaults[k] for k in keys})
        self.lock_x_var.set(defaults["lock_x"])
        self.lock_y_var.set(defaults["lock_y"])
        self._sync_widgets()

    def _on_test(self):
        """Show a sample popup at the chosen position on the real screen."""
        self._close_preview()
        origin = position.popup_origin(self.settings, self.monitors, self._popup_size())
        if origin is None:
            return
        preview = ctk.CTkToplevel(self)
        preview.overrideredirect(True)
        preview.geometry(f"{position.POPUP_WIDTH}x{position.POPUP_HEIGHT}+{origin[0]}+{origin[1]}")
        preview.configure(fg_color="#242424")
        icon = os.path.join(app_config.APP_DIR, "icons", "final", "light", "open", "caps-lock-finally.png")
        try:
            image = ctk.CTkImage(dark_image=Image.open(icon), size=(100, 100))
            ctk.CTkLabel(preview, text="", image=image).pack(expand=True, fill="both", padx=5, pady=5)
        except OSError:
            ctk.CTkLabel(preview, text="Preview").pack(expand=True, fill="both")
        preview.attributes("-topmost", True)
        self._preview = preview
        self._preview_job = self.after(PREVIEW_MS, self._close_preview)

    def _close_preview(self):
        if getattr(self, "_preview_job", None) is not None:
            self.after_cancel(self._preview_job)
            self._preview_job = None
        if self._preview is not None:
            if self._preview.winfo_exists():
                self._preview.destroy()
            self._preview = None

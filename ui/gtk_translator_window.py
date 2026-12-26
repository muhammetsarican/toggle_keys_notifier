"""The translator window drawn with GTK (Linux): the translation box's card with a text field.

Opened by a left click on the tray icon (translate.py --window), next to the icon. It looks like
the translation box (ui/gtk_translate_window.py: same colours, title, buttons and rounded
corners) and behaves like a tray popup: it takes the keyboard focus and closes when you click
outside it, move the mouse far away from it (AWAY_DISTANCE; ui/pointer_away.py), press Escape,
or click ✕ (or the tray icon again). Type or paste text, press
Translate or Shift+Enter (Ctrl+Enter works too; Enter alone starts a new line); "→ XX"
translates to the other language, like in the box. The result is copied only with Copy.
"""
import hashlib
import signal
import threading
import time

from ui.gtk_translate_window import (ACCENT, COLOURS, FOCUS_GRACE, RADIUS, Gdk, GLib, Gtk, _css,  # noqa: E402
                                     _Pointer)
import app_config  # noqa: E402
import translator  # noqa: E402
from ui import position  # noqa: E402
from ui.pointer_away import AwayWatcher  # noqa: E402

WIDTH = 540
TITLE = f"{app_config.APP_NAME}: Translator"
AWAY_DISTANCE = 200      # px from the window's edges: the mouse further away closes it
MARGIN = 12              # from the tray icon / the screen edge
FIELD = {"dark": "#2e2e2e", "light": "#f7f7f7"}
ERROR_RGB = "#e06c6c"


def _extra_css(c, field):
    return f"""
    .card .field {{ background-color: {field}; border-radius: {RADIUS - 4}px; padding: 6px 8px; }}
    .card textview, .card textview text {{ background-color: {field}; color: {c['text']}; font-size: 15px;
                                          caret-color: {c['text']}; -gtk-secondary-caret-color: {c['text']}; }}
    .card label.placeholder {{ color: {c['dim']}; font-size: 15px; }}
    .card label.counter-error {{ color: {ERROR_RGB}; }}
    .card button.translate {{ background-color: {ACCENT}; color: white; padding: 3px 14px; }}
    """


class GtkTranslatorWindow:
    def __init__(self, point=None):
        self.settings = app_config.load_settings()
        theme = self.settings.get("theme") if self.settings.get("theme") in COLOURS else "dark"
        provider = Gtk.CssProvider()
        provider.load_from_data((_css(COLOURS[theme]) + _extra_css(COLOURS[theme], FIELD[theme])).encode())
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.point = point
        self.target = self.settings["translate_to"]
        self.alternative = self.settings["translate_alt"]
        self.translation = ""
        self._busy = False
        self._menu_open = False
        self._had_focus = False
        self._focused_at = 0.0
        self._shown = False
        self._copy_reset = None
        self._away_after_menu = False
        self._build()
        self._set_languages()
        self._count()
        self._place()
        self._away = AwayWatcher(self.window, TITLE, AWAY_DISTANCE, self._on_pointer_away)
        self._away.start()

    # ---- layout -------------------------------------------------------
    def _build(self):
        # Like the box: a managed window without a frame, so it can get the keyboard focus.
        window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, title=TITLE)
        window.set_decorated(False)
        window.set_skip_taskbar_hint(True)
        window.set_skip_pager_hint(True)
        window.set_keep_above(True)
        window.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        window.set_resizable(False)
        visual = window.get_screen().get_rgba_visual()
        if visual is not None:
            window.set_visual(visual)
            window.set_app_paintable(True)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("card")
        card.set_size_request(WIDTH, -1)
        window.add(card)

        # TRANSLATE TO [English ▾]            [→ TR] [⚙] [✕]
        header = Gtk.Box(spacing=6)
        title = self._label("TRANSLATE TO", "title")
        title.set_line_wrap(False)
        title.set_max_width_chars(-1)
        header.pack_start(title, False, False, 0)
        header.set_valign(Gtk.Align.START)
        self.language_button = self._button("", "copy", self._open_language_menu)
        self.language_button.set_valign(Gtk.Align.CENTER)
        header.pack_start(self.language_button, False, False, 0)
        header.pack_start(Gtk.Box(), True, True, 0)
        self.swap_button = self._button("", "swap", self._on_swap)
        header.pack_start(self.swap_button, False, False, 0)
        options = self._button("⚙", "close", self._on_options)
        options.get_style_context().add_class("options")
        options.set_tooltip_text("Translation settings")
        header.pack_start(options, False, False, 0)
        header.pack_start(self._button("✕", "close", lambda *_a: Gtk.main_quit()), False, False, 0)
        card.pack_start(header, False, False, 0)

        # The text, with a placeholder while it is empty
        self.text_view = Gtk.TextView()
        self.text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.text_view.set_accepts_tab(False)
        self.text_view.set_left_margin(2)     # so the cursor isn't hidden at the very edge
        self.buffer = self.text_view.get_buffer()
        self.buffer.connect("changed", lambda *_a: self._on_text_changed())
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_min_content_height(150)
        scroller.set_max_content_height(320)
        scroller.set_propagate_natural_height(True)
        scroller.add(self.text_view)
        self.placeholder = Gtk.Label(label="Type or paste text…", xalign=0)
        self.placeholder.get_style_context().add_class("placeholder")
        self.placeholder.set_valign(Gtk.Align.START)
        self.placeholder.set_halign(Gtk.Align.START)
        self.placeholder.set_margin_start(4)   # just after the cursor
        overlay = Gtk.Overlay()
        overlay.add(scroller)
        overlay.add_overlay(self.placeholder)
        overlay.set_overlay_pass_through(self.placeholder, True)
        field = Gtk.Box()
        field.get_style_context().add_class("field")
        field.pack_start(overlay, True, True, 0)
        card.pack_start(field, False, False, 0)

        # 30/5,000 characters                  [Paste] [Translate]
        actions = Gtk.Box(spacing=6)
        self.counter = self._label("", "footer")
        actions.pack_start(self.counter, True, True, 0)
        actions.pack_start(self._button("Paste", "copy", self._on_paste), False, False, 0)
        self.translate_button = self._button("Translate", "translate", lambda *_a: self._translate())
        actions.pack_start(self.translate_button, False, False, 0)
        card.pack_start(actions, False, False, 0)

        # The translation (hidden until there is one)
        self.divider = Gtk.Separator()
        card.pack_start(self.divider, False, False, 2)
        self.result = self._label("", "result")
        self.result.set_selectable(True)
        card.pack_start(self.result, False, False, 0)
        footer = Gtk.Box(spacing=6)
        self.footer = self._label("", "footer")
        footer.pack_start(self.footer, True, True, 0)
        self.copy_button = self._button("Copy", "copy", self._on_copy)
        footer.pack_start(self.copy_button, False, False, 0)
        card.pack_start(footer, False, False, 0)
        self.result_widgets = (self.divider, self.result, footer)

        window.connect("focus-in-event", self._on_focus_in)
        window.connect("focus-out-event", self._on_focus_out)
        window.connect("key-press-event", self._on_key)
        window.connect("delete-event", lambda *_a: Gtk.main_quit())
        self.window = window

    @staticmethod
    def _label(text, css_class):
        label = Gtk.Label(label=text, xalign=0)
        label.set_line_wrap(True)
        label.set_max_width_chars(1)        # wrap at the card's width, not the text's
        label.get_style_context().add_class(css_class)
        return label

    @staticmethod
    def _button(text, css_class, callback):
        button = Gtk.Button(label=text)
        button.set_can_focus(False)
        button.get_style_context().add_class(css_class)
        button.connect("clicked", callback)
        return button

    # ---- languages ---------------------------------------------------------
    def _set_languages(self):
        self.language_button.set_label(f"{translator.LANGUAGES.get(self.target, self.target)} ▾")
        self.swap_button.set_label(f"→ {self.alternative.split('-')[0].upper()}")
        self.swap_button.set_tooltip_text(f"Translate to {translator.LANGUAGES.get(self.alternative, self.alternative)}")

    def _open_language_menu(self, button):
        menu = Gtk.Menu()
        for code, name in translator.LANGUAGES.items():
            item = Gtk.MenuItem(label=name)
            item.connect("activate", lambda _i, c=code: self._choose_target(c))
            menu.append(item)
        menu.show_all()
        menu.connect("deactivate", lambda *_a: GLib.timeout_add(300, self._menu_closed))
        self._menu_open = True   # the menu takes the focus: that is not a click outside
        menu.popup_at_widget(button, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)
        self._menu = menu

    def _menu_closed(self):
        self._menu_open = False
        if self._away_after_menu:   # the mouse went far away while the menu was open: watch again
            self._away_after_menu = False
            self._away.start()
        self.window.present_with_time(Gtk.get_current_event_time() or int(time.monotonic() * 1000) & 0xFFFFFFFF)
        return False

    def _choose_target(self, code):
        if code == self.alternative:   # picked the other language: swap the two
            self.alternative = self.target
        self.target = code
        self._set_languages()
        if self._text() and not self._busy:
            self._translate()

    def _on_swap(self, _button):
        self.target, self.alternative = self.alternative, self.target
        self._set_languages()
        if self._text() and not self._busy:
            self._translate()

    # ---- text --------------------------------------------------------------
    def _text(self):
        start, end = self.buffer.get_bounds()
        return self.buffer.get_text(start, end, False).strip()

    def _on_text_changed(self):
        self.placeholder.set_visible(self.buffer.get_char_count() == 0)
        self._count()

    def _count(self):
        """'812/5000 characters' (or bytes while MyMemory translates); red when too long."""
        limit, unit = translator.current_limit()
        count = translator.measure(self._text(), unit)
        self.counter.set_text(f"{count:,}/{limit:,} {unit} · Shift+Enter translates")
        context = self.counter.get_style_context()
        (context.add_class if count > limit else context.remove_class)("counter-error")
        return count <= limit

    def _on_paste(self, _button):
        text = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text()
        if text:
            self.buffer.insert_at_cursor(text)
        self.text_view.grab_focus()

    # ---- translating (network in a thread, results applied in GTK's thread) --------
    def _translate(self):
        text = self._text()
        if self._busy or not text:
            return
        if not self._count():
            self._show_result("The text is too long for the translator.", error=True)
            return
        self._busy = True
        self.translate_button.set_label("Translating...")
        threading.Thread(target=self._worker, args=(text, self.target, self.alternative), daemon=True).start()

    def _worker(self, text, target, alternative):
        try:
            result = ("ok",) + translator.translate(text, target, alternative)
        except translator.TranslatorError as e:
            result = ("error", str(e))
        except Exception as e:  # never leave the window waiting
            result = ("error", f"Could not translate: {e}")
        GLib.idle_add(self._done, result)

    def _done(self, result):
        self._busy = False
        self.translate_button.set_label("Translate")
        if result[0] == "error":
            self._show_result(result[1], error=True)
            return False
        _ok, translation, language, service = result
        self._show_result(translation, footer=f"To {translator.LANGUAGES.get(language, language)} · "
                                              f"{translator.service_note(service)}")
        self._count()   # the limit can change (e.g. MyMemory while Google refuses)
        return False

    def _show_result(self, text, footer="", error=False):
        self.translation = "" if error else text
        self.result.set_text(text)
        (self.result.get_style_context().add_class if error else self.result.get_style_context().remove_class)("error")
        self.footer.set_text(footer)
        for widget in self.result_widgets:
            widget.show_all()
        self.copy_button.set_visible(bool(self.translation))
        self.copy_button.set_label("Copy")
        self._place()

    def _on_copy(self, _button):
        if not self.translation:
            return
        # Tell the Translate button that this clipboard change is ours (not a new selection).
        fingerprint = hashlib.blake2b(self.translation.strip().encode("utf-8"), digest_size=8).hexdigest()
        app_config.update_state(own_copy_at=time.time(), own_copy=fingerprint)
        if not translator.copy_to_clipboard(self.translation):
            clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            clipboard.set_text(self.translation, -1)
            clipboard.store()
        self.copy_button.set_label("Copied ✓")
        if self._copy_reset is not None:
            GLib.source_remove(self._copy_reset)
        self._copy_reset = GLib.timeout_add(1500, self._reset_copy_label)

    def _reset_copy_label(self):
        self._copy_reset = None
        self.copy_button.set_label("Copy")
        return False

    # ---- placing -----------------------------------------------------------
    def _place(self):
        """Next to the tray icon (above it when the tray is at the bottom of the screen, below
        it at the top), kept on the screen; without the click position, at the pointer."""
        card = self.window.get_child()
        card.show_all()
        if not self.translation and not self.result.get_text():
            for widget in self.result_widgets:
                widget.hide()
        self.placeholder.set_visible(self.buffer.get_char_count() == 0)
        self.window.resize(1, 1)   # shrink to the content
        natural = self.window.get_preferred_size()[1]
        width, height = max(WIDTH, natural.width), natural.height
        point = self.point
        if point is None:
            try:
                point = _Pointer().winfo_pointerxy()
            except Exception:
                point = None
        monitors = position.list_monitors()
        monitor = None
        if point is not None:
            monitor = next((m for m in monitors if m.x <= point[0] < m.x + m.width
                            and m.y <= point[1] < m.y + m.height), None)
        monitor = monitor or position.primary_monitor(monitors)
        if monitor is not None:
            if point is None:
                point = (monitor.x + monitor.width // 2, monitor.y + monitor.height // 2)
            left = point[0] - width / 2
            below = point[1] < monitor.y + monitor.height / 2   # the tray is at the top
            top = point[1] + MARGIN if below else point[1] - MARGIN - height
            left = max(monitor.x + MARGIN, min(monitor.x + monitor.width - width - MARGIN, left))
            top = max(monitor.y + MARGIN, min(monitor.y + monitor.height - height - MARGIN, top))
            self.window.move(round(left), round(top))
        self.window.show()
        if not self._shown:   # first time: ask for the focus (to type, and to notice clicks outside)
            self._shown = True
            self.window.present_with_time(Gtk.get_current_event_time() or int(time.monotonic() * 1000) & 0xFFFFFFFF)
            self.text_view.grab_focus()

    # ---- focus: close when clicked outside --------------------------------
    def _on_focus_in(self, *_args):
        if not self._had_focus:
            self._focused_at = time.monotonic()
        self._had_focus = True
        return False

    def _on_focus_out(self, *_args):
        if not self._had_focus or self._menu_open:
            return False
        if time.monotonic() - self._focused_at < FOCUS_GRACE:
            # Lost right after opening (e.g. the tray was still active): take it back.
            GLib.idle_add(lambda: self.window.present_with_time(
                int(time.monotonic() * 1000) & 0xFFFFFFFF) and False)
            return False
        GLib.idle_add(Gtk.main_quit)   # the focus went to another window: clicked outside
        return False

    def _on_pointer_away(self):
        if self._menu_open:   # the language list may reach further out; decide after it closes
            self._away_after_menu = True
            return
        Gtk.main_quit()

    def _on_options(self, *_args):
        """The menu, on its Translation page; this window closes."""
        from ui import tray
        tray.open_translation_settings()
        Gtk.main_quit()

    def _on_key(self, _window, event):
        ctrl = event.state & Gdk.ModifierType.CONTROL_MASK
        if event.keyval == Gdk.KEY_Escape:
            Gtk.main_quit()
            return True
        shift = event.state & Gdk.ModifierType.SHIFT_MASK
        if (ctrl or shift) and event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):   # Enter alone: a new line
            self._translate()
            return True
        return False

    def run(self):
        # Closed by another start (the tray icon or the shortcut again): quit normally, so the
        # KWin script is unloaded.
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda *_a: (Gtk.main_quit(), False)[1])
        try:
            Gtk.main()
        finally:
            self._away.stop()
        self.window.destroy()

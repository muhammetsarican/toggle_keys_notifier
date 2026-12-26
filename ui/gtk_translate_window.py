"""The translation box drawn with GTK (Linux), for real rounded corners also on Wayland.

Same box as ui/translate_window.py (CustomTkinter, used on Windows and when GTK is missing):
the translation of the selected text, a Copy button, a button to translate to the other
language, and the source text. A Tk window cannot be transparent, so on Wayland its corners
cannot be rounded; a GTK window gets a visual with an alpha channel. It runs through XWayland
(GDK_BACKEND=x11) because Wayland does not let a window choose its own position.

The box takes the keyboard focus when it opens, so it can close when you click outside it:
Wayland does not tell an app about clicks in other windows, but clicking elsewhere moves the
focus away, and the box closes on that. Escape closes it too, and Ctrl+C copies the
translation, and so does its ✕ button. A translation stays until then; only short messages
(errors, "turned off") close by themselves after a few seconds, unless the mouse is over them.
"""
import hashlib
import os
import threading
import time

os.environ["GDK_BACKEND"] = "x11"

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import app_config  # noqa: E402
import translator  # noqa: E402
from ui import active_screen, position  # noqa: E402

BOX_WIDTH = 420
RADIUS = 12
SOURCE_PREVIEW_CHARS = 120
# Messages (errors, "turned off") close by themselves; a translation stays until it is closed.
MESSAGE_SHOW_MS = 4000
FOCUS_GRACE = 0.4   # seconds after opening in which losing the focus is not "clicked outside"
# Same colours as the key popups (ui/main.py THEMES) and the Tk box.
COLOURS = {
    "dark": {"bg": "#242424", "text": "#EBEBEB", "dim": "#9e9e9e", "button": "#4d4d4d",
             "button_hover": "#5c5c5c", "divider": "#4d4d4d", "close_hover": "#474747"},
    "light": {"bg": "#EBEBEB", "text": "#242424", "dim": "#666666", "button": "#c7c7c7",
              "button_hover": "#b3b3b3", "divider": "#c7c7c7", "close_hover": "#cccccc"},
}
ACCENT, ACCENT_HOVER, ERROR_COLOUR = "#1f6aa5", "#144870", "#e06c6c"


def _css(c):
    return f"""
    window {{ background: transparent; }}
    .card {{ background-color: {c['bg']}; border-radius: {RADIUS}px; padding: 12px 16px; }}
    .card label {{ color: {c['text']}; }}
    .card label.title {{ color: {c['dim']}; font-weight: bold; font-size: 11px; }}
    .card label.result {{ font-size: 16px; }}
    .card label.dim {{ color: {c['dim']}; }}
    .card label.footer {{ color: {c['dim']}; font-size: 11px; }}
    .card label.error {{ color: {ERROR_COLOUR}; }}
    .card separator {{ background-color: {c['divider']}; min-height: 1px; }}
    .card button {{ border: none; box-shadow: none; background-image: none; border-radius: 6px;
                   min-height: 0; min-width: 0; padding: 2px 10px; font-weight: bold; font-size: 11px; }}
    .card button.copy {{ background-color: {c['button']}; color: {c['text']}; }}
    .card button.copy:hover {{ background-color: {c['button_hover']}; }}
    .card button.swap {{ background-color: {ACCENT}; color: white; }}
    .card button.swap:hover {{ background-color: {ACCENT_HOVER}; }}
    .card button.close {{ background-color: transparent; color: {c['dim']}; padding: 2px 6px; font-size: 12px; }}
    .card button.close:hover {{ background-color: {c['close_hover']}; }}
    .card button.close.options {{ font-size: 16px; padding: 0px 5px; }}
    .card button label {{ color: inherit; }}
    """


class _Pointer:
    """winfo_pointerxy() for ui/active_screen.py (X11), from GDK."""

    def winfo_pointerxy(self):
        seat = Gdk.Display.get_default().get_default_seat()
        _screen, x, y = seat.get_pointer().get_position()
        return x, y


class GtkTranslateBox:
    def __init__(self, clipboard_only=False):
        self.settings = app_config.load_settings()
        self.target = self.settings.get("translate_to", "en")
        self.alternative = self.settings.get("translate_alt", "tr")
        colours = COLOURS.get(self.settings.get("theme"), COLOURS["dark"])
        provider = Gtk.CssProvider()
        provider.load_from_data(_css(colours).encode())
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.translation = ""
        self._hide_source = None
        self._copy_reset = None
        self._hovered = False
        self._build()
        try:
            self.text, self.source = translator.get_text(None, clipboard_only)
        except translator.TranslatorError as e:
            self._show_message(str(e), error=True)
            return
        self._start(self.target, self.alternative)

    # ---- layout -------------------------------------------------------
    def _build(self):
        # A normal (managed) window without a frame, so the window manager can give it the focus
        # (a popup / override-redirect window cannot get it), kept above other windows.
        window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, title="Toggle Keys Notifier: Translate")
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
        card.set_size_request(BOX_WIDTH, -1)
        window.add(card)

        header = Gtk.Box(spacing=6)
        self.title = self._label("TRANSLATING...", "title")
        header.pack_start(self.title, True, True, 0)
        self.copy_button = self._button("Copy", "copy", self._on_copy)
        self.swap_button = self._button("", "swap", self._on_swap)
        options = self._button("⚙", "close", self._on_options)
        options.get_style_context().add_class("options")
        options.set_tooltip_text("Translation settings")
        close = self._button("✕", "close", lambda *_a: Gtk.main_quit())
        for widget in (self.copy_button, self.swap_button, options, close):
            header.pack_start(widget, False, False, 0)
        card.pack_start(header, False, False, 0)

        self.result = self._label("", "result")
        card.pack_start(self.result, False, False, 0)
        self.divider = Gtk.Separator()
        card.pack_start(self.divider, False, False, 2)
        self.footer = self._label("", "footer")
        card.pack_start(self.footer, False, False, 0)

        window.connect("enter-notify-event", lambda *_a: self._set_hovered(True))
        window.connect("leave-notify-event", self._on_leave)
        window.connect("focus-in-event", self._on_focus_in)
        window.connect("focus-out-event", self._on_focus_out)
        window.connect("key-press-event", self._on_key)
        window.connect("delete-event", lambda *_a: Gtk.main_quit())
        self._had_focus = False
        self._focused_at = 0.0
        self._shown = False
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

    def _set_class(self, widget, css_class, on):
        (widget.get_style_context().add_class if on else widget.get_style_context().remove_class)(css_class)

    # ---- translating (network in a thread, results applied in GTK's thread) --------
    def _start(self, target, alternative):
        self.title.set_text("TRANSLATING...")
        self.copy_button.hide()
        self.swap_button.hide()
        self.result.set_text(self._preview(self.text))
        self._set_class(self.result, "dim", True)
        self.footer.set_text("")
        self._place()
        threading.Thread(target=self._worker, args=(target, alternative), daemon=True).start()

    def _worker(self, target, alternative):
        try:
            result = ("ok",) + translator.translate(self.text, target, alternative)
        except translator.TranslatorError as e:
            result = ("error", str(e))
        except Exception as e:  # never leave the box waiting
            result = ("error", f"Could not translate: {e}")
        GLib.idle_add(self._done, result)

    def _done(self, result):
        if result[0] == "error":
            self._show_message(result[1], error=True)
            return False
        _ok, translation, language, service = result
        self.translation = translation
        self.title.set_text(f"TRANSLATED TO {translator.LANGUAGES.get(language, language).upper()}")
        self.other = self.alternative if language == self.target else self.target
        self.swap_button.set_label(f"→ {self.other.split('-')[0].upper()}")
        self.copy_button.set_label("Copy")
        self.result.set_text(translation)
        self._set_class(self.result, "dim", False)
        self.footer.set_text(f"{translator.service_note(service)} · from the {self.source}\n{self._preview(self.text)}")
        self.copy_button.show()
        self.swap_button.show()
        self._place()
        self._cancel_hide()   # stays until closed (✕, Esc or a click outside)
        return False

    def _show_message(self, message, error=False):
        self.title.set_text("TRANSLATE")
        self.copy_button.hide()
        self.swap_button.hide()
        self.result.set_text(message)
        self._set_class(self.result, "error", error)
        self.divider.hide()
        self.footer.hide()
        self._place()
        self._schedule_hide(MESSAGE_SHOW_MS + (2000 if error else 0))

    # ---- buttons ------------------------------------------------------
    def _on_options(self, *_args):
        """The menu, on its Translation page; this box closes."""
        from ui import tray
        tray.open_translation_settings()
        Gtk.main_quit()

    def _on_copy(self, _button):
        if not self.translation:
            return
        # Tell the Translate button that this clipboard change is ours (not a new selection).
        fingerprint = hashlib.blake2b(self.translation.strip().encode("utf-8"), digest_size=8).hexdigest()
        app_config.update_state(own_copy_at=time.time(), own_copy=fingerprint)
        if not translator.copy_to_clipboard(self.translation):
            clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            clipboard.set_text(self.translation, -1)
            clipboard.store()   # hand it to the clipboard manager, so it stays after the box closes
        self.copy_button.set_label("Copied ✓")
        if self._copy_reset is not None:
            GLib.source_remove(self._copy_reset)
        self._copy_reset = GLib.timeout_add(1500, self._reset_copy_label)

    def _reset_copy_label(self):
        self._copy_reset = None
        self.copy_button.set_label("Copy")
        return False

    def _on_swap(self, _button):
        self._cancel_hide()
        self._start(self.other, None)

    # ---- showing, placing and hiding ---------------------------------
    @staticmethod
    def _preview(text):
        flat = " ".join(text.split())
        return flat if len(flat) <= SOURCE_PREVIEW_CHARS else flat[:SOURCE_PREVIEW_CHARS - 1] + "…"

    def _place(self):
        """Show the box above where the key popups appear (same screen and position settings).
        The size is worked out before the window is shown, so it appears in place."""
        self.window.get_child().show_all()
        if not self.translation:
            self.copy_button.hide()
            self.swap_button.hide()
        if not self.footer.get_text():
            self.divider.hide()
            self.footer.hide()
        self.window.resize(1, 1)  # shrink to the content
        natural = self.window.get_preferred_size()[1]
        width, height = max(BOX_WIDTH, natural.width), natural.height
        popup = (position.POPUP_WIDTH, position.POPUP_HEIGHT)
        monitors = position.list_monitors()
        active = None
        if self.settings.get("screen_mode") == "active":
            active, _method = active_screen.detect(monitors, _Pointer())
        targets = position.find_monitors(monitors, position.target_names(self.settings, active))
        if targets:
            monitor = targets[0]
            x, y = position.resolve_offset(self.settings, monitor, popup)
            left, top = position.offset_to_screen(monitor, x, y, popup)
            # Same centre and bottom edge as the key popup, kept on the screen.
            box_left = left + popup[0] / 2 - width / 2
            box_top = top + popup[1] - height
            box_left = max(monitor.x, min(monitor.x + monitor.width - width, box_left))
            box_top = max(monitor.y, min(monitor.y + monitor.height - height, box_top))
            self.window.move(round(box_left), round(box_top))
        self.window.show()
        if not self._shown:   # first time: ask for the focus (needed to notice clicks outside)
            self._shown = True
            self.window.present_with_time(Gtk.get_current_event_time() or int(time.monotonic() * 1000) & 0xFFFFFFFF)

    # ---- focus: close when clicked outside --------------------------------
    def _on_focus_in(self, *_args):
        if not self._had_focus:
            self._focused_at = time.monotonic()
        self._had_focus = True
        return False

    def _on_focus_out(self, *_args):
        if not self._had_focus:
            return False
        if time.monotonic() - self._focused_at < FOCUS_GRACE:
            # Lost right after opening (e.g. another window was just closing): take it back.
            GLib.idle_add(lambda: self.window.present_with_time(
                int(time.monotonic() * 1000) & 0xFFFFFFFF) and False)
            return False
        GLib.idle_add(Gtk.main_quit)   # the focus went to another window: clicked outside the box
        return False

    def _on_key(self, _window, event):
        ctrl = event.state & Gdk.ModifierType.CONTROL_MASK
        if event.keyval == Gdk.KEY_Escape:
            Gtk.main_quit()
            return True
        if ctrl and event.keyval in (Gdk.KEY_c, Gdk.KEY_C):
            self._on_copy(None)
            return True
        return False

    def _set_hovered(self, hovered):
        self._hovered = hovered
        return False

    def _on_leave(self, _window, event):
        if event.detail != Gdk.NotifyType.INFERIOR:   # not just moving onto a child widget
            self._hovered = False
        return False

    def _cancel_hide(self):
        if self._hide_source is not None:
            GLib.source_remove(self._hide_source)
            self._hide_source = None

    def _schedule_hide(self, ms):
        self._cancel_hide()
        self._hide_source = GLib.timeout_add(ms, self._hide_when_idle)

    def _hide_when_idle(self):
        self._hide_source = None
        if self._hovered:  # keep it while the mouse is over it
            self._hide_source = GLib.timeout_add(1000, self._hide_when_idle)
            return False
        Gtk.main_quit()
        return False

    def run(self):
        Gtk.main()
        self.window.destroy()

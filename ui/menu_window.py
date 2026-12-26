import customtkinter as ctk

import app_config
from ui import active_screen, position
from ui.about_tab import AboutTab
from ui.settings_tab import SettingsTab
from ui.translator_window import set_window_icon

TABS = ("Settings", "Translation", "About")
# Room left for panels and the title bar when the contents are taller than the screen.
SCREEN_MARGIN = 120
MIN_HEIGHT = 300
REMEMBER_SIZE_MS = 400
SIZE_KEY = "menu_content_size"   # in state.json: the largest tab's size, from the last time
BUILD_LATER_MS = 150   # tabs not shown at first are built this long after the window appears


class MenuWindow(ctk.CTk):
    """The app's menu window (runs as the normal user): Settings, Translation and About tabs."""

    def __init__(self, tab="Settings"):
        super().__init__()
        # Hidden while it is built: Tk shows a new window at its first idle moment, and the
        # window manager places it then (KWin ignores a later move), so it is shown only once
        # its size and position are set.
        self.withdraw()
        ctk.set_appearance_mode(app_config.load_settings()["theme"])

        self.title(app_config.APP_NAME)
        self._set_icon()
        # Opened in the middle of the screen the mouse is on (KDE: KWin's active screen, which
        # follows the mouse), or of the primary screen when that can't be told.
        self._monitor = self._screen_with_mouse()
        self._centred = False

        # Each tab scrolls, so the window can be made smaller than its contents.
        self.tabview = ctk.CTkTabview(self, fg_color="transparent", command=self._on_tab_clicked)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        for name in TABS:
            self.tabview.add(name)
        self._scrolls = {}
        self._pages = {}
        self._fitted = None   # window size (pixels) after the last _fit_window
        self._remember_job = None

        # Building a tab takes a few tenths of a second (CustomTkinter draws every widget), so
        # only the tab to show is built before the window appears; the others right after it is
        # shown (Settings first), or at once when their tab is clicked. The window is sized for
        # the largest tab (Settings), so switching tabs doesn't resize it: until Settings is
        # built, its size from the last time is used.
        tab = tab if tab in TABS else "Settings"
        # Shown first: the window is fitted to the shown tab (hidden tabs don't count). Only
        # call set() for another tab, once: every set() hides the other tabs 100 ms later, so
        # two quick set() calls would hide both tabs.
        if tab != "Settings":
            self.tabview.set(tab)
        self._build_page(tab)
        self._fit_window()
        self.deiconify()
        self.after(BUILD_LATER_MS, self._build_next_page)

    def _build_page(self, name):
        if name in self._pages:
            return
        scroll = ctk.CTkScrollableFrame(self.tabview.tab(name), fg_color="transparent", corner_radius=0)
        scroll.pack(fill="both", expand=True)
        if name == "About":
            page = AboutTab(scroll)
        else:
            page = SettingsTab(scroll, on_layout_change=self._fit_window,
                               section="translation" if name == "Translation" else "general")
        page.pack(fill="both", expand=True)
        self._scrolls[name] = scroll
        self._pages[name] = page

    def _build_next_page(self):
        missing = [name for name in ("Settings",) + TABS if name not in self._pages]
        if not missing:
            return
        self._build_page(missing[0])
        self._fit_window()
        self.after(BUILD_LATER_MS, self._build_next_page)

    def _on_tab_clicked(self):
        if self.tabview.get() not in self._pages:
            self._build_page(self.tabview.get())
            self._fit_window()

    def _set_icon(self):
        set_window_icon(self)

    def _fit_window(self):
        """Size the window to its contents (CustomTkinter starts windows at a fixed default size),
        at most as tall as the screen. Once the user has resized it, keep their size."""
        if not self._pages:
            return
        self.update_idletasks()
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        width = round(max(page.winfo_reqwidth() for page in self._pages.values()) / scaling)
        height = round(max(page.winfo_reqheight() for page in self._pages.values()) / scaling)
        if "Settings" in self._pages:
            if app_config.load_state().get(SIZE_KEY) != [width, height]:
                app_config.update_state(**{SIZE_KEY: [width, height]})
        else:
            saved = app_config.load_state().get(SIZE_KEY)
            if isinstance(saved, list) and len(saved) == 2 and all(isinstance(v, int) for v in saved):
                width, height = max(width, saved[0]), max(height, saved[1])
        for scroll in self._scrolls.values():
            scroll.configure(width=width, height=height)
        self.update_idletasks()  # so the window's requested size includes them
        if self._fitted is not None and self.winfo_ismapped() \
                and (self.winfo_width(), self.winfo_height()) != self._fitted:
            return  # resized by the user
        window_width = round(self.winfo_reqwidth() / scaling)
        screen_height = self._monitor.height if self._monitor is not None else self.winfo_screenheight()
        window_height = min(round(self.winfo_reqheight() / scaling), round(screen_height / scaling) - SCREEN_MARGIN)
        self.geometry(f"{window_width}x{window_height}")
        if not self._centred:
            self._centred = True
            self._centre(round(window_width * scaling), round(window_height * scaling))
        # Not narrower than the contents (they have a fixed width); any height, with scrolling.
        self.minsize(window_width, MIN_HEIGHT)
        # The size it really got (in pixels), once the window manager has applied it.
        self._fitted = None
        if self._remember_job is not None:
            self.after_cancel(self._remember_job)
        self._remember_job = self.after(REMEMBER_SIZE_MS, self._remember_size)

    def _screen_with_mouse(self):
        monitors = position.list_monitors()
        if not monitors:
            return None
        name, _method = active_screen.detect(monitors, widget=self)
        return position.find_monitor(monitors, name)

    def _centre(self, width, height):
        """Put the window (width x height pixels) in the middle of its screen."""
        m = self._monitor
        if m is None:
            return
        x = m.x + max(0, (m.width - width) // 2)
        y = m.y + max(0, (m.height - height) // 2)
        self.geometry(f"+{x}+{y}")   # positions are not scaled by CustomTkinter

    def _remember_size(self):
        self._remember_job = None
        if self.winfo_ismapped():
            self._fitted = (self.winfo_width(), self.winfo_height())
        else:
            self._remember_job = self.after(REMEMBER_SIZE_MS, self._remember_size)

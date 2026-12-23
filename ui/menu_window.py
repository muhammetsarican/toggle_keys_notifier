import os
import platform

import customtkinter as ctk
from PIL import Image, ImageTk

import app_config
from ui.about_tab import AboutTab
from ui.settings_tab import SettingsTab

TABS = ("Settings", "About")
# Room left for panels and the title bar when the contents are taller than the screen.
SCREEN_MARGIN = 120
MIN_HEIGHT = 300
REMEMBER_SIZE_MS = 400


class MenuWindow(ctk.CTk):
    """The app's menu window (runs as the normal user): Settings and About tabs."""

    def __init__(self, tab="Settings"):
        super().__init__()
        ctk.set_appearance_mode(app_config.load_settings()["theme"])

        self.title(app_config.APP_NAME)
        self._set_icon()

        # Each tab scrolls, so the window can be made smaller than its contents.
        self.tabview = ctk.CTkTabview(self, fg_color="transparent")
        self.tabview.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self._scrolls = []
        self._pages = []
        for name, page_class in (("Settings", SettingsTab), ("About", AboutTab)):
            scroll = ctk.CTkScrollableFrame(self.tabview.add(name), fg_color="transparent", corner_radius=0)
            scroll.pack(fill="both", expand=True)
            options = {"on_layout_change": self._fit_window} if page_class is SettingsTab else {}
            page = page_class(scroll, **options)
            page.pack(fill="both", expand=True)
            self._scrolls.append(scroll)
            self._pages.append(page)
        self._fitted = None   # window size (pixels) after the last _fit_window
        self._remember_job = None

        # Size the window for the largest tab (Settings, shown first by default), so switching
        # tabs does not resize it.
        self._fit_window()
        # Only call set() for another tab: every set() hides the other tabs 100 ms later, so two
        # quick set() calls would hide both tabs.
        if tab in TABS and tab != "Settings":
            self.tabview.set(tab)

    def _set_icon(self):
        if platform.system() == "Windows":
            # On Windows CustomTkinter replaces the icon with its own unless iconbitmap() is used.
            try:
                self.iconbitmap(os.path.join(app_config.APP_DIR, "icons", "keyboard.ico"))
                return
            except Exception:
                pass
        path = os.path.join(app_config.APP_DIR, "icons", "final", "light", "default.png")
        try:
            self._icon = ImageTk.PhotoImage(Image.open(path))
            self.iconphoto(True, self._icon)
        except Exception:
            pass

    def _fit_window(self):
        """Size the window to its contents (CustomTkinter starts windows at a fixed default size),
        at most as tall as the screen. Once the user has resized it, keep their size."""
        if len(self._pages) < len(TABS):
            return  # still building the tabs; fitted once they are all there
        self.update_idletasks()
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        width = round(max(page.winfo_reqwidth() for page in self._pages) / scaling)
        height = round(max(page.winfo_reqheight() for page in self._pages) / scaling)
        for scroll in self._scrolls:
            scroll.configure(width=width, height=height)
        self.update_idletasks()  # so the window's requested size includes them
        if self._fitted is not None and self.winfo_ismapped() \
                and (self.winfo_width(), self.winfo_height()) != self._fitted:
            return  # resized by the user
        window_width = round(self.winfo_reqwidth() / scaling)
        window_height = min(round(self.winfo_reqheight() / scaling),
                            round(self.winfo_screenheight() / scaling) - SCREEN_MARGIN)
        self.geometry(f"{window_width}x{window_height}")
        # Not narrower than the contents (they have a fixed width); any height, with scrolling.
        self.minsize(window_width, MIN_HEIGHT)
        # The size it really got (in pixels), once the window manager has applied it.
        self._fitted = None
        if self._remember_job is not None:
            self.after_cancel(self._remember_job)
        self._remember_job = self.after(REMEMBER_SIZE_MS, self._remember_size)

    def _remember_size(self):
        self._remember_job = None
        if self.winfo_ismapped():
            self._fitted = (self.winfo_width(), self.winfo_height())
        else:
            self._remember_job = self.after(REMEMBER_SIZE_MS, self._remember_size)

import os
import platform

import customtkinter as ctk
from PIL import Image, ImageTk

import app_config
from ui.about_tab import AboutTab
from ui.settings_tab import SettingsTab

TABS = ("Settings", "About")


class MenuWindow(ctk.CTk):
    """The app's menu window (runs as the normal user): Settings and About tabs."""

    def __init__(self, tab="Settings"):
        super().__init__()
        ctk.set_appearance_mode(app_config.load_settings()["theme"])

        self.title(app_config.APP_NAME)
        self.resizable(False, False)
        self._set_icon()

        self.tabview = ctk.CTkTabview(self, fg_color="transparent")
        self.tabview.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        SettingsTab(self.tabview.add("Settings"), on_layout_change=self._fit_window).pack(fill="both", expand=True)
        AboutTab(self.tabview.add("About")).pack(fill="both", expand=True)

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
        """CustomTkinter starts windows at a fixed default size; size this one to its contents."""
        self.update_idletasks()
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        self.geometry(f"{round(self.winfo_reqwidth() / scaling)}x{round(self.winfo_reqheight() / scaling)}")

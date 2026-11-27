import os

import customtkinter as ctk
from PIL import Image, ImageTk

import app_config


class SettingsWindow(ctk.CTk):
    """Settings page: one on/off switch per toggle key. Changes are saved immediately."""

    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")

        self.title("Toggle Keys Notifier Settings")
        self.geometry("340x230")
        self.resizable(False, False)
        self._set_icon()

        self.settings = app_config.load_settings()
        self.vars = {}

        self.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(self, text="Show notification for", font=ctk.CTkFont(size=16, weight="bold"),
                     anchor="w").grid(row=0, column=0, padx=24, pady=(20, 10), sticky="ew")

        for row, (name, label) in enumerate(app_config.KEY_LABELS.items(), start=1):
            var = ctk.BooleanVar(value=self.settings[name])
            self.vars[name] = var
            ctk.CTkSwitch(self, text=label, variable=var, onvalue=True, offvalue=False,
                          command=lambda n=name: self._on_toggle(n),
                          font=ctk.CTkFont(size=14)
                          ).grid(row=row, column=0, padx=24, pady=8, sticky="w")

    def _set_icon(self):
        path = os.path.join(app_config.APP_DIR, "icons", "final", "light", "default.png")
        try:
            self._icon = ImageTk.PhotoImage(Image.open(path))
            self.iconphoto(True, self._icon)
        except Exception:
            pass

    def _on_toggle(self, name):
        # Re-read first so a value changed elsewhere (e.g. auto_update) is not overwritten.
        self.settings = app_config.load_settings()
        self.settings[name] = bool(self.vars[name].get())
        try:
            app_config.save_settings(self.settings)
        except OSError as e:
            app_config.log("could not save settings:", e)

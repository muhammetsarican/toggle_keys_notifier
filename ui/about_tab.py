import os
import platform
import threading
import webbrowser

import customtkinter as ctk
from PIL import Image

import app_config
import updater

COLOR_LINK = "#4a9eda"


class AboutTab(ctk.CTkFrame):
    """About tab of the menu: app info, links and an update check."""

    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        self._check_result = None
        self._update_command = None

        # Header: icon, name, version, description
        icon_path = os.path.join(app_config.APP_DIR, "icons", "final", "light", "default.png")
        try:
            icon = ctk.CTkImage(dark_image=Image.open(icon_path), size=(72, 72))
            ctk.CTkLabel(self, text="", image=icon).grid(row=0, column=0, pady=(24, 6))
        except OSError:
            pass
        ctk.CTkLabel(self, text=app_config.APP_NAME, font=ctk.CTkFont(size=22, weight="bold")
                     ).grid(row=1, column=0)
        ctk.CTkLabel(self, text=f"Version {app_config.get_version()}", text_color=("gray35", "gray70")
                     ).grid(row=2, column=0, pady=(2, 10))
        ctk.CTkLabel(self, text="Shows a notification when Caps Lock, Num Lock or Scroll Lock\n"
                                "is turned on or off.", justify="center"
                     ).grid(row=3, column=0, pady=(0, 18))

        # Details
        info = ctk.CTkFrame(self, fg_color="transparent")
        info.grid(row=4, column=0)
        rows = (
            ("Developer", app_config.AUTHOR, None),
            ("Website", app_config.WEBSITE_URL.replace("https://", ""), app_config.WEBSITE_URL),
            ("GitHub", app_config.REPO_URL.replace("https://", ""), app_config.REPO_URL),
            ("Feedback", app_config.FEEDBACK_EMAIL, f"mailto:{app_config.FEEDBACK_EMAIL}"),
            ("License", f"{app_config.LICENSE} License", f"{app_config.REPO_URL}/blob/main/LICENSE"),
        )
        for row, (label, value, url) in enumerate(rows):
            ctk.CTkLabel(info, text=label, text_color=("gray35", "gray70"), anchor="e", width=90
                         ).grid(row=row, column=0, padx=(0, 14), pady=3, sticky="e")
            self._value_label(info, value, url).grid(row=row, column=1, pady=3, sticky="w")

        # Updates
        updates = ctk.CTkFrame(self, fg_color="transparent")
        updates.grid(row=5, column=0, pady=(24, 0))
        self.check_button = ctk.CTkButton(updates, text="Check for updates", command=self._on_check)
        self.check_button.grid(row=0, column=0, columnspan=2)
        self.status = ctk.CTkLabel(updates, text="", justify="center")
        self.status.grid(row=1, column=0, columnspan=2, pady=(10, 0))
        self.command_entry = ctk.CTkEntry(updates, width=430, font=ctk.CTkFont(family="monospace", size=12))
        self.copy_button = ctk.CTkButton(updates, text="Copy", width=60, command=self._on_copy)
        self.download_button = ctk.CTkButton(updates, text="Download from GitHub",
                                             command=lambda: webbrowser.open(f"{app_config.REPO_URL}/releases/latest"))

    @staticmethod
    def _value_label(master, text, url):
        if url is None:
            return ctk.CTkLabel(master, text=text, anchor="w")
        label = ctk.CTkLabel(master, text=text, anchor="w", text_color=COLOR_LINK, cursor="hand2",
                             font=ctk.CTkFont(underline=True))
        label.bind("<Button-1>", lambda _e: webbrowser.open(url))
        return label

    # ------------------------------------------------------------------ #
    # Update check (network in a thread, results applied on the Tk thread)
    # ------------------------------------------------------------------ #
    def _on_check(self):
        self.check_button.configure(state="disabled", text="Checking...")
        self.status.configure(text="", text_color=("gray10", "gray90"))
        self.command_entry.grid_remove()
        self.copy_button.grid_remove()
        self.download_button.grid_remove()
        self._check_result = None
        threading.Thread(target=self._check_worker, daemon=True).start()
        self.after(100, self._poll_check)

    def _check_worker(self):
        conf = updater.read_install_conf()
        source = conf or {"REPO_URL": app_config.REPO_URL, "REPO_REF": "release"}
        try:
            self._check_result = ("ok", conf, updater.fetch_latest_version(source))
        except Exception as e:
            self._check_result = ("error", conf, str(e))

    def _poll_check(self):
        if self._check_result is None:
            self.after(100, self._poll_check)
            return
        kind, conf, value = self._check_result
        self.check_button.configure(state="normal", text="Check for updates")
        if kind == "error":
            self.status.configure(text=f"Could not check for updates:\n{value}", text_color="#e06c6c")
            return
        current = app_config.get_version()
        pinned = updater.pinned_version(conf)
        if pinned:
            # Installed with --version: it stays on that release until updated by hand.
            self._update_command = f"sudo {conf['PREFIX']}/install.sh --update"
            self.status.configure(text=f"This install stays on {pinned} (installed with --version).\n"
                                       f"The latest release is {value}. To follow the latest release again:")
            self._show_command()
            return
        if updater.parse_version(value) <= updater.parse_version(current):
            self.status.configure(text=f"You're up to date ({current}).", text_color="#6cc070")
            return
        if conf is None:
            if platform.system() == "Windows" or app_config.IS_FROZEN:
                # Windows: no automatic updates; the new version is downloaded from GitHub Releases.
                self.status.configure(text=f"Version {value} is available (you have {current}).")
                self.download_button.grid(row=2, column=0, columnspan=2, pady=(8, 0))
            else:
                self.status.configure(text=f"Version {value} is available (you have {current}).\n"
                                           "This copy wasn't installed with install.sh; update it with git pull.")
            return
        self._update_command = f"sudo {conf['PREFIX']}/install.sh --update"
        self.status.configure(text=f"Version {value} is available (you have {current}).\n"
                                   "It's installed automatically, or right away with:")
        self._show_command()

    def _show_command(self):
        self.command_entry.configure(state="normal")
        self.command_entry.delete(0, "end")
        self.command_entry.insert(0, self._update_command)
        self.command_entry.configure(state="readonly")
        self.command_entry.grid(row=2, column=0, pady=(8, 0), padx=(0, 6))
        self.copy_button.grid(row=2, column=1, pady=(8, 0))

    def _on_copy(self):
        self.clipboard_clear()
        self.clipboard_append(self._update_command or "")
        self.copy_button.configure(text="Copied")
        self.after(1500, lambda: self.copy_button.configure(text="Copy"))

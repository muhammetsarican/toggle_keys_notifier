# Contributing

Thanks for helping with Toggle Keys Notifier! Bug reports, tests on other desktops and code
are all welcome. Issues labelled
[good first issue](https://github.com/muhammetsarican/toggle_keys_notifier/labels/good%20first%20issue)
are a good place to start.

## Reporting a bug

Please include:

- your system: distribution and desktop (e.g. "Arch, KDE Plasma 6, Wayland") or Windows version,
- the app version (menu → **About**),
- what you did, what you expected and what happened,
- the log:
  - Linux: `journalctl --user -u toggle_keys_notifier.service -n 100`
  - Windows: `%APPDATA%\toggle_keys_notifier\log.txt`
- for problems with the **Translate button** (next to selected text): run the notifier from the
  source code with `TKN_DEBUG=1 .venv/bin/python main.py` and include its `[selection …]` lines.
  They show each selection event and decision, but never the selected text.

## Running it from the source code

```bash
git clone https://github.com/muhammetsarican/toggle_keys_notifier.git
cd toggle_keys_notifier
python3 -m venv --system-site-packages .venv   # system packages: needed for the Linux tray icon
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py    # the notifier (popups, tray icon)
.venv/bin/python menu.py    # the menu (Settings / About)
```

On Windows use `py -m venv .venv` and `.venv\Scripts\python`. If the installed notifier is
running, quit it first (tray icon → **Quit**) so you don't get two popups.

To try a full install: `./install.sh` (Linux). To build the Windows `.exe` files:
`build_windows.ps1` (see the [README](README.md#building-the-exe-files-yourself)).

## How the code is organised

| Path | What it does |
| --- | --- |
| `main.py` | Starts the notifier |
| `backend/main.py` | Reads the lock key state (keyboard LEDs on Linux, `GetKeyState` on Windows) |
| `ui/main.py` | The popup windows |
| `ui/position.py`, `ui/active_screen.py` | Which screen(s) and where the popup appears |
| `ui/tray.py` | Tray icon |
| `menu.py`, `ui/menu_window.py`, `ui/settings_tab.py`, `ui/about_tab.py` | The menu window |
| `app_config.py` | Settings, paths, version |
| `autostart.py`, `sound.py` | Start at login, sounds |
| `translate.py`, `translator.py`, `ui/translate_window.py`, `ui/gtk_translate_window.py` | Translate selection (shortcut, services, result box; GTK on Linux for rounded corners, CustomTkinter on Windows) |
| `ui/selection_button.py`, `ui/gtk_selection_button.py` | The optional "Translate" button next to selected text (the GTK helper draws it with rounded corners on Linux) |
| `updater.py`, `install.sh` | Linux install and automatic updates (checksum-verified) |
| `build_windows.ps1`, `.github/workflows/release.yml` | Windows build and releases |

## Guidelines

- **Only read the lock key state.** No part of the app may read key presses (that includes the
  translator: it only reads the selection or clipboard when its shortcut or button is pressed; the
  selection button counts each selection's characters and drops the text at once) or send anything
  to the keyboard. This is the app's main promise to its users.
- **Keep Linux and Windows working.** Put system-specific code behind
  `platform.system()` checks, like the existing code does.
- **Small, focused pull requests** are easiest to review. Describe how you tested the change
  (which system and desktop).
- **User-visible changes:** update the README too.
- **Commit messages** follow the style in the history: `feat: …`, `fix: …`, `docs: …`.
- **New dependencies, images or sounds:** they must have a license that allows
  redistribution; add them to [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

There are no automated tests yet (adding them is a good first issue). Until then, please try
your change by hand: popups for Caps/Num/Scroll Lock (also holding a key), the menu, and
anything your change touches.

## License

By contributing, you agree that your contributions are licensed under the project's
[MIT License](LICENSE).

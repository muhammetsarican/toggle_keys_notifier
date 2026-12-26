# Toggle Keys Notifier

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Website](https://img.shields.io/badge/website-togglekeys.freehour.dev-blue)](https://togglekeys.freehour.dev)

Toggle keys notifier is a gui app that shows you a box when toggle keys opened or closed

🌐 **Website:** [togglekeys.freehour.dev](https://togglekeys.freehour.dev)

## Features

- Shows a popup when **Caps Lock**, **Num Lock** or **Scroll Lock** is turned on or off
- Runs on **Linux** (installer script) and **Windows** (`.exe` files)
- **Only reads the key state**: it watches the keyboard lights (LEDs) and never reads your key presses or touches the keyboard, and it runs as your normal user
- **Dark** and **light** theme, **Start at login** and an optional **sound** when a key is turned on or off, in the menu
- **Tray icon** with **Open menu**, **Translate selection** and a **translator window** (when translation is turned on; left-click the icon) and **Quit**
- **Translate selection** (optional, off by default): select text anywhere, press your shortcut, and the translation (for example Turkish ⇄ English) appears in a box with a **Copy** button. Nothing is read while you type. Online for free, or **offline** on your computer after a one-time download
- **Menu** with a **Settings** tab, to turn the popup on or off for each key and to choose the **screens** (one or several, or only the **active screen**) and the **position** of the popup with drag and drop
- **About** tab with version information, links and an update check
- **OTA updates**: installed copies update themselves when a new version is published, and show an **Updated 👍🫰** popup afterwards

# Windows

## Installation

1. Download `toggle-keys-notifier-windows-<version>.zip` from the [latest release](https://github.com/muhammetsarican/toggle_keys_notifier/releases/latest).
2. Extract it to a folder that will stay put, for example `%LOCALAPPDATA%\Programs\Toggle Keys Notifier`. Keep the three programs in the same folder:
   - `Toggle Keys Notifier.exe`: the notifier (shows the popups).
   - `Toggle Keys Notifier Menu.exe`: the menu (Settings / Translation / About).
   - `Toggle Keys Notifier Translate.exe`: translates the copied text (see below).
3. Run `Toggle Keys Notifier.exe`. If Windows SmartScreen says it "protected your PC", choose **More info → Run anyway**. The programs aren't code-signed.
4. Open `Toggle Keys Notifier Menu.exe` and turn on **Start at login** in the General section, so the notifier starts every time you log in.

## What's different on Windows

- **Key state:** read from Windows (the toggle state of each key) instead of the keyboard lights.
- **Active screen:** the screen with the mouse pointer.
- **Start at login:** adds the notifier to `HKEY_CURRENT_USER\...\CurrentVersion\Run`, so no admin rights are needed.
- **Settings:** stored in `%APPDATA%\toggle_keys_notifier\settings.json`. Errors are written to `log.txt` in the same folder.
- **Updates aren't automatic:**
  1. **About → Check for updates** tells you when a new version exists, with a button to download it.
  2. To update, choose **Quit** from the notifier's tray icon.
  3. Replace both `.exe` files with the new ones, then start the notifier again.
- **Translate selection:** `Toggle Keys Notifier Translate.exe` translates the **copied** text, since Windows has no "selected text" like Linux. Copy the text (Ctrl+C), then run it. With **Show a Translate button when text is copied** turned on in the menu, a **Translate** button appears at the mouse pointer each time you copy text. To give the program a hotkey instead, create a shortcut to it: right-click → **Show more options → Send to → Desktop (create shortcut)**. Then open the shortcut's **Properties** and set **Shortcut key**, for example Ctrl+Alt+T.
- **Stopping the notifier:** right-click its tray icon and choose **Quit**. The tray menu also has **Open menu**. Starting it twice is harmless; the second copy exits straight away.

## Building the .exe files yourself

On Windows, with [Python](https://www.python.org/downloads/) 3.9 or newer installed, run this in the project folder:

```powershell
powershell -ExecutionPolicy Bypass -File build_windows.ps1
```

It builds both programs with [PyInstaller](https://pyinstaller.org) into `dist\`. It also creates `dist\toggle-keys-notifier-windows-<version>.zip`, containing the programs and the license files of everything bundled into them.

Publishing a release (which also builds the Windows zip) is described in [Publishing a release](#publishing-a-release-maintainers).

# Linux

## Requirements

- A Linux desktop running X11, or Wayland with XWayland
- `sudo` and Python 3. The installer pulls in everything else (Python venv and Tk)
- systemd, if you want the notifier to start automatically at login

The installer supports these package managers: **apt** (Debian, Ubuntu, Mint, Pop!\_OS), **dnf/yum** (Fedora, RHEL, Rocky, Alma), **pacman** (Arch, Manjaro, EndeavourOS) and **zypper** (openSUSE). On other distributions, install the packages yourself and run the script with `--skip-deps`.

## Installation

### Quick install (one command)

Run this as your normal user. The script asks for your sudo password when it needs it.

```bash
curl -fsSL https://github.com/muhammetsarican/toggle_keys_notifier/releases/latest/download/install.sh | bash
```

To pass installer options, add `bash -s --` and then the options:

```bash
curl -fsSL https://github.com/muhammetsarican/toggle_keys_notifier/releases/latest/download/install.sh | bash -s -- --no-service
```

The script downloads the latest release into a temporary folder and **checks its SHA-256 checksum** against the release's `SHA256SUMS` file. If the checksum doesn't match, it stops without installing anything. Otherwise it installs the release and deletes the temporary folder. Use `wget -qO-` instead of `curl -fsSL` if you prefer wget.

This one-liner downloads the installer of the latest **release** too, not the newest code on `main`. So a new, untested commit can't break an installation.

### Installing a specific version

To install an exact release instead of the latest one, add `--version`:

```bash
curl -fsSL https://github.com/muhammetsarican/toggle_keys_notifier/releases/latest/download/install.sh | bash -s -- --version 1.9.0
```

It's checksum-verified like any install. The install then **stays on that version**: it gets no automatic updates, so a newer release can't change it until you decide to. `--version` works for releases from 1.9.0 on, the first ones with checksums. To switch versions later, or to go back to following the latest release, see [Updating by hand](#updating-by-hand).

To install a branch instead of a release (for testing), put `TKN_REF=<branch>` before `bash`. Branches have no published checksum, so the installer warns that the download is **not verified**.

> Piping a script into `bash` runs it immediately. If you'd like to read it first, download it, look through it, then run it:
>
> ```bash
> curl -fsSLO https://github.com/muhammetsarican/toggle_keys_notifier/releases/latest/download/install.sh
> less install.sh
> bash install.sh
> ```

### Install from a clone

```bash
git clone https://github.com/muhammetsarican/toggle_keys_notifier.git
cd toggle_keys_notifier
./install.sh
```

The installer:

1. Installs the system packages: Python 3, `venv` and `tkinter`.
2. Copies the app to `/opt/toggle_keys_notifier` (owned by root).
3. Creates a virtual environment in `/opt/toggle_keys_notifier/venv` and installs the packages in [`requirements.txt`](requirements.txt).
4. Creates the `toggle-keys-notifier` and `toggle-keys-notifier-menu` launchers (linked into `/usr/local/bin`) and adds a **Toggle Keys Notifier** entry to your app menu.
5. Adds the sudo rule `/etc/sudoers.d/toggle_keys_notifier`. It lets your user run **only** the app's updater as root without a password, so automatic updates can install new versions into `/opt`. The notifier itself runs as your normal user.
6. Installs, enables and starts the systemd **user** service `toggle_keys_notifier.service`, so the notifier starts at every login.

### Installer options

| Option            | Description                                                                                                                                           |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--prefix DIR`    | Install directory (default: `/opt/toggle_keys_notifier`)                                                                                              |
| `--user NAME`     | Desktop user that runs the notifier (default: the user that invoked `sudo`)                                                                           |
| `--display VALUE` | Display to use when the session does not set one (default: current `$DISPLAY` or `:0`)                                                                |
| `--skip-deps`     | Do not install system packages                                                                                                                        |
| `--no-service`    | Do not install the systemd user service                                                                                                               |
| `--no-start`      | Install and enable the service, but do not (re)start it (used by OTA updates)                                                                         |
| `--update`        | Update an existing install to the latest version, keeping its install options                                                                         |
| `--version X.Y.Z` | Install this release instead of the latest, or with `--update` switch to it (older ones too). The install then stays on it, with no automatic updates |
| `--uninstall`     | Remove everything the installer added                                                                                                                 |
| `-h`, `--help`    | Show help                                                                                                                                             |

## Menu

Open **Toggle Keys Notifier** from your app menu, or run:

```bash
toggle-keys-notifier-menu                # opens the Settings tab
toggle-keys-notifier-menu --translation  # opens the Translation tab
toggle-keys-notifier-menu --about        # opens the About tab
```

Right-clicking the app-menu entry also offers **About**. The menu has three tabs: **Settings**, **Translation** and **About**.

## Settings

Changes are saved immediately, and the running notifier picks them up without a restart.

### General

- **Theme:** **Dark** or **Light**. It changes both the popups (dark background with light icons, or light background with dark icons) and the menu.
- **Start at login:** starts the notifier automatically when you log in.
  - With the default install it turns the systemd user service on or off, the same as `systemctl --user enable` / `disable`. Updates and reinstalls keep your choice.
  - If you installed with `--no-service`, it adds or removes an autostart entry in `~/.config/autostart` instead.
  - It can't be changed when the app wasn't installed with `install.sh`.
- **Play sound:** plays a short sound whenever a popup is shown: a rising "blip" when a key is turned on, a falling one when it's turned off. **▶** plays both so you can hear them.
  - It uses the first audio player it finds: `pw-play` (PipeWire), `paplay` (PulseAudio) or `aplay` (ALSA).
  - It's off by default, and only plays for keys whose popup is switched on.
  - The sounds (`sounds/on.wav`, `sounds/off.wav`) were made for this project and are covered by its MIT license.

### Show notification for

The Settings tab has one switch per key: **Caps Lock**, **Num Lock** and **Scroll Lock**. Turn a switch off to stop the popup for that key.

### Screens and position

- **Show on:** choose **Selected screens** to show the popup on the screens ticked below, or **Active screen** to show it only on the screen you're working on.
  - In Active screen mode the tick boxes are disabled, the map shows a box on every screen, and the settings page shows which screen is active right now.
  - How the active screen is found:

    | Desktop                                     | Active screen                                                                                                                                    | Detected via |
    | ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ | ------------ |
    | KDE Plasma (Wayland or X11)                 | The screen with the mouse pointer (KDE's default), or the screen of the focused window if _Active screen follows mouse_ is off in KDE's settings | KWin         |
    | Other X11 desktops                          | The screen with the mouse pointer                                                                                                                | The X server |
    | GNOME on Wayland and other Wayland desktops | Can't be detected: Wayland doesn't let apps see where the pointer or focused window is                                                           | –            |

  - If the active screen can't be detected, the popup is shown on the primary screen, and the settings page says so.

- **Screens:** tick every monitor the popup should appear on. It's shown on all ticked monitors at the same time, in the same position relative to each screen's centre. The list is detected automatically; press ⟳ after plugging in or removing a monitor. At least one screen stays ticked.
  - The primary monitor is remembered as "primary", so it follows whichever screen is primary.
  - Ticked monitors that aren't connected are skipped. If none of them is connected, the popup uses the primary monitor.
- **Drag and drop:** the map shows your monitors as they're arranged, with a blue box on every ticked screen. Dragging any box moves all of them.
  - Dropping a box on a screen that isn't ticked moves that box's screen there.
  - Clicking inside a ticked screen moves the boxes to that spot.
  - With the map selected, the arrow keys move the boxes 1 px at a time, or 10 px with Shift.
- **Coordinates from the centre:** positions are measured from the **centre of the chosen screen**. `(0, 0)` is the exact centre, x grows to the right and y grows downwards. For example, `(0, 400)` is horizontally centred, 400 px below the centre. The current position is shown next to the **X**/**Y** fields, and you can also type exact values into them.
- **Lock X to centre / Lock Y to centre:** pins that axis to the centre (0). With X locked, the popup stays horizontally centred and you can only move it up and down.
- **Kept on screen:** positions are limited so the whole popup stays visible. On a 1080 px tall screen, y can go up to ±477.
- **Test** shows a sample popup at the chosen position on every ticked screen for a moment. **Reset** returns to the default, the bottom centre of the primary monitor.

Settings are stored in `~/.config/toggle_keys_notifier/settings.json`:

```json
{
  "capslock": true,
  "numlock": true,
  "scrolllock": false,
  "auto_update": true,
  "monitors": ["", "HDMI-A-1"],
  "screen_mode": "selected",
  "custom_position": true,
  "position_x": 0,
  "position_y": 400,
  "lock_x": true,
  "lock_y": false
}
```

`"screen_mode"` is `"selected"` (the screens in `"monitors"`) or `"active"` (only the active screen). In `"monitors"`, `""` means the primary monitor; the example shows the popup on the primary monitor and on HDMI-A-1. A `"monitor"` value from version 1.2.0 is carried over automatically. `"custom_position": false` uses the default bottom-centre position.

## About

The About tab shows:

- the installed version,
- the developer,
- links to the website ([togglekeys.freehour.dev](https://togglekeys.freehour.dev)), the GitHub page, feedback email and license.

**Check for updates** looks up the latest version on GitHub. If a newer one exists, it shows the `install.sh --update` command, with a **Copy** button. Updates also install automatically (see below).

## Translate selection

Select some text in any program, press your keyboard shortcut, and a box shows its translation where the key popups appear. Click **Copy** in the box to put the translation on the clipboard, ready to paste with Ctrl+V. Nothing is copied unless you click it.

**Optional, and off by default.** Turn it on with the switch on the menu's **Translation** tab; its options appear only then. While it's off, nothing is translated or sent anywhere: the shortcut only says that translation is turned off, the Translate button doesn't appear, and the tray menu has no **Translate selection** item.

- **The text:** the selection, meaning text highlighted with the mouse. When nothing is selected, the clipboard is used. Run `toggle-keys-notifier-translate --clipboard` to always use the clipboard.
- **Languages:** text is translated to the **Translate to** language (default English). Text that's already in that language goes to the second language (default Turkish), so one shortcut covers TR → EN and EN → TR. The **→ XX** button in the box translates to the other language. Choose both languages in the menu's **Translate selection** section.
- **Look:** a rounded card in your theme's colours. On Linux it's drawn with GTK, so the corners are truly rounded, also on Wayland. On Windows it's rounded as well.
- **Settings:** **⚙** in the box (and in the translator window) opens the menu's **Translation** tab.
- **Closing it:** click anywhere outside the box, click **✕**, or press **Escape**. **Ctrl+C** copies the translation. While it's open the box has the keyboard focus, so clicking back into your window closes it and you can keep typing. A translation stays open until you close it; only short messages (such as an error) close by themselves after a few seconds.
- **Also from the tray:** the tray icon's menu has **Translate selection**.
- **Translator window:** left-click the tray icon, press its own shortcut (see below), or choose **Open translator** (or run `toggle-keys-notifier-translate --window`) to type or paste text and translate it. It opens next to the tray icon and looks like the translation box. Pick **Translate to**, press **Translate** or **Shift+Enter** (Enter alone starts a new line), and click **Copy** for the result. Text that's already in that language goes to your second language, and **→ XX** translates to the other language, like in the box. Like a tray popup, it closes when you click outside it, move the mouse more than 200 px away from it (once the mouse has been near it; on Wayland only on KDE, which reports the pointer position), press **Escape**, click **✕**, or click the tray icon or press its shortcut again, so copy text first and use **Paste**. It uses the same online or offline translator as the box.
- **Translator shortcut** (under the tray switch): click **Set…** and press a shortcut, for example Meta+Shift+T. It opens the translator window, and closes it again. It's registered as a desktop shortcut, so it works also while the notifier isn't running (Meta is the Windows / Super key).
  - **KDE Plasma:** it's added to System Settings → **Keyboard → Shortcuts** as **Toggle Keys Notifier: Translator**, where you can change it too. A shortcut that's already in use (for example Meta+L, which locks the screen) is refused with its owner's name.
  - **GNOME:** it's added as a custom shortcut (Settings → **Keyboard → Custom Shortcuts**).
  - **Windows:** it's a hotkey on a shortcut in the Start menu, so it needs Ctrl and/or Alt (Windows doesn't allow the Windows key). Click **Remove** before you delete the app's folder.
  - **Other desktops:** the menu shows the command to add as a custom shortcut in the desktop's keyboard settings.
  - `install.sh --uninstall` removes it.
- **Tray icon** (the switch at the bottom of the menu's **Translation** tab; it works also while translation is off): shows the notifier in the system tray, next to the clock. While translation is on, the keyboard icon has a small blue 文A badge. Its menu has **Open menu** (Settings / About) and **Quit**, and while translation is turned on also **Open translator** and **Translate selection**.
  - **Left click:** opens the translator window while translation is turned on (click again to close it), otherwise the menu.
  - **Quit** stops the notifier until you start it again or log in again; the systemd service doesn't restart it after a normal quit.
  - **Linux:** the icon is a StatusNotifierItem over D-Bus (with PyGObject, which `install.sh` installs), so a left click can open the translator. It shows up in KDE Plasma, Xfce and Cinnamon, and in GNOME with the AppIndicator extension, which Ubuntu has by default. On a tray without StatusNotifierItem support, AppIndicator is used instead (the AyatanaAppIndicator library); a left click then opens the menu. When it isn't available, the switch is disabled with a note. Run the installer again (without `--skip-deps`) to add it.
  - **Windows:** the icon is in the notification area. Click **^** if Windows hides it.
- **Translate button (optional):** turn on **Show a Translate button next to selected text** in the menu. A small **Translate** button then appears next to the mouse pointer whenever you select text; click it instead of pressing the shortcut. It never takes the focus. It disappears when you move the mouse away from it (about 160 px; on Wayland only on KDE, which reports the pointer position) or after 4 seconds. Cancelling a selection by clicking elsewhere isn't reported by the system, since the text stays selected for middle-click pasting, so moving away is what hides the button.
  - It's placed at the **mouse pointer**, because no program can know where another program's selected text is. When you select with the mouse, that's the end of the selection.
  - **Look:** a rounded blue button with a translate icon (文A). Under **Button** in the menu, choose **Icon + text** (icon and "Translate · 40/500") or **Icon** (just the icon; the count appears when you point at it). On Linux it's drawn with GTK, so its corners are truly rounded, even on Wayland. On Windows the corners are rounded as well. Without GTK it falls back to a square CustomTkinter button.
  - It shows how many characters are selected against the translation limit, for example **Translate · 812/5000**. Over the limit it turns red (**Too long · 5005/5000**) and clicking it does nothing.
    - To count, the app reads each selection when it's made. The text is counted in memory and dropped at once: it's never stored, logged or sent, and it's translated only when you click.
    - Empty and non-text selections (images, files) get no button.
    - The limit is that of the service that will translate. Google allows **5000 characters**. When Google refuses requests, which happens often for keyless use, MyMemory translates instead and allows **500 bytes**. The button then counts bytes, for example **Translate · 40/500**; letters like ç, ğ, ş and ü take 2 bytes each.
    - After Google refuses, translations go straight to MyMemory for an hour, then Google is tried again. This is remembered in `~/.config/toggle_keys_notifier/state.json`.
  - It doesn't appear for selections that password managers mark as sensitive, or when a clipboard manager just puts an old selection back.
  - **Works on:** KDE Plasma (the pointer position comes from KWin) and other X11 desktops. On Sway, Hyprland and other wlroots desktops the button appears above the popup position, since they don't tell apps where the pointer is. GNOME on Wayland doesn't report selections at all, so there the switch is disabled and the shortcut is the way to go.

**Setting up the shortcut** (the command is `toggle-keys-notifier-translate`):

- **KDE Plasma:** System Settings → **Keyboard → Shortcuts → Add New → Application**. Choose **Toggle Keys Notifier: Translate selection** and set a shortcut, for example Meta+T.
- **GNOME:** Settings → **Keyboard → Keyboard Shortcuts → View and Customise → Custom Shortcuts → +**. Use `toggle-keys-notifier-translate` as the command.
- **Xfce, Cinnamon and others:** add a custom keyboard shortcut with the same command.

**Privacy:**
- Nothing you type is read or recorded. The app only reads the selection or clipboard at the moment you press the shortcut.
- That text is sent to **Google Translate**, using [deep-translator](https://github.com/nidhaloff/deep-translator), free and without an API key. Google often refuses such keyless requests ("too many requests"), so the free [MyMemory](https://mymemory.translated.net) API is used then. After a refusal, MyMemory is used directly for an hour. MyMemory accepts up to 500 bytes per request and about 5000 characters a day.
  - **More MyMemory translations:** enter an email address under **Menu → Translate selection → MyMemory email** to raise MyMemory's free limit from 5,000 to **50,000 characters a day**. An account is optional (if you want one, [create a MyMemory account](https://translated.com/top/sign-up?ref=mm) and enter the same address); MyMemory asks for the address so it can reach you about problems, and it is sent with each request to MyMemory. See [togglekeys.freehour.dev/translation-limits.html](https://togglekeys.freehour.dev/translation-limits.html).
  - **What is left today:** MyMemory doesn't report it, so the app counts the characters it sent in the last 24 hours (in `state.json`) and shows an estimate in the menu and in the translation box. When MyMemory says the limit is used up, the box says when it is available again.
- The box shows which service translated the text. Don't translate text you wouldn't want to send to these services.

**Offline translation (optional):** choose **Translate with → Offline** in the menu and click **Download**. The text is then translated on your computer and never sent anywhere, also without an internet connection.
- **What is downloaded, once:** the translation engine ([CTranslate2](https://github.com/OpenNMT/CTranslate2) with SentencePiece, NumPy and py3langid for language detection, about 50 MB from PyPI) and one [OPUS-MT](https://github.com/Helsinki-NLP/Opus-MT) model per direction for your two languages, from this project's `offline-models-1` GitHub release. English ↔ Turkish is about 440 MB; smaller pairs such as English ↔ German about 150 MB. Every file is checked against its SHA-256 before use.
- **Where:** `~/.local/share/toggle_keys_notifier/offline` (Windows: `%LOCALAPPDATA%\toggle_keys_notifier\offline`). **Delete offline files** in the menu removes it all.
- **Languages:** all of the menu's languages except Japanese (there's no good English → Japanese OPUS-MT model yet). Between two languages other than English, the text goes through English, so four models are downloaded.
- **Quality and speed:** the larger "tc-big" models are used where they exist (Turkish, French, Spanish, Italian, Portuguese, Russian, Ukrainian, Arabic, Korean). A sentence takes well under a second on a normal CPU.
- **No fallback:** if something is missing, for example text in a third language, the box shows an error instead of sending the text online. Switch back to **Online** any time.
- Models and their licenses (CC BY 4.0 or Apache 2.0): [`offline_models.json`](offline_models.json) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Maintainers build them with the **Offline models** workflow (`.github/workflows/offline-models.yml`).

## Updates (OTA)

The notifier updates itself. About a minute after it starts, and then every 6 hours, it compares the installed [`VERSION`](VERSION) with the [latest GitHub release](https://github.com/muhammetsarican/toggle_keys_notifier/releases/latest). When the release is newer, the notifier:

1. downloads the release's Linux archive and **checks its SHA-256 checksum** against the release's `SHA256SUMS` file. If it doesn't match, the update stops and nothing is installed; the next check tries again.
2. runs its `install.sh` with your original install options (saved in `/opt/toggle_keys_notifier/install.conf`),
3. restarts itself on the new version.

Installs made before checksums existed followed the `main` branch; they switch to releases automatically.

After an update, the next time the notifier starts it shows an **Updated! 👍🫰** popup with an update icon in the usual popup position (on every ticked screen), with the old and new version (for example `1.1.1 → 1.2.0`). This happens however the update was installed: automatically, with `--update`, or by running the installer again.

If an update fails partway (for example, the network drops while packages are downloading), the previous version is restored and the update is tried again at the next check.

The new version number shows in the popup when the notifier starts. Update activity is written to the service log:

```bash
journalctl --user -u toggle_keys_notifier.service | grep toggle_keys_notifier
```

### Updating by hand

Use the installer's `--update` option to update right away. Any of these works:

```bash
# one command, no clone needed
curl -fsSL https://github.com/muhammetsarican/toggle_keys_notifier/releases/latest/download/install.sh | bash -s -- --update

# from the installed copy
sudo /opt/toggle_keys_notifier/install.sh --update

# from your clone
./install.sh --update
```

`--update` does the following:

- Checks GitHub for a newer release, and does nothing if you're already up to date.
- Checks the download's SHA-256 checksum.
- Installs the update with the options you originally installed with (user, display, `--no-service`, branch).
- Restarts the notifier.
- Restores the previous version if the update fails.

To switch to a **specific release**, newer or older, add `--version`. For example, go back to 1.9.0 if a new release causes a problem:

```bash
sudo /opt/toggle_keys_notifier/install.sh --update --version 1.9.0
```

The install then stays on that version, and automatic updates stop. `--update` without `--version` returns it to the latest release and turns automatic updates back on. The menu's **About** tab shows when an install is held at a version.

If you installed with a custom `--prefix`, pass it again. To only see the installed and latest versions:

```bash
/opt/toggle_keys_notifier/venv/bin/python /opt/toggle_keys_notifier/updater.py --check
```

To turn automatic updates off, set `"auto_update": false` in `~/.config/toggle_keys_notifier/settings.json`.

Installed copies pick up a new release at their next automatic check, or right away with `--update`.

To reinstall from scratch, for example to change install options, run the installer without `--update`.

## Publishing a release (maintainers)

1. Bump [`VERSION`](VERSION) (for example `1.8.0` → `1.9.0`), commit and push.
2. On GitHub, publish a release whose tag is `v` + that version (for example `v1.9.0`).
3. The [Release](.github/workflows/release.yml) workflow then:
   - checks that the tag matches `VERSION`, and stops if it doesn't,
   - builds `toggle-keys-notifier-<version>.tar.gz` (Linux) and `toggle-keys-notifier-windows-<version>.zip` (Windows .exe files),
   - writes their SHA-256 checksums to `SHA256SUMS`,
   - attaches all three files to the release.

   Installs and updates use these files. Until a release with `SHA256SUMS` exists, the curl install and automatic updates can't find a version to install.

You can also start the workflow by hand from the **Actions** tab. The files are then a download on the run's page.

## Verifying a download yourself

Every release has a `SHA256SUMS` file. To check a file you downloaded:

```bash
sha256sum -c --ignore-missing SHA256SUMS          # Linux, in the folder with both files
```

```powershell
Get-FileHash .\toggle-keys-notifier-windows-1.9.0.zip -Algorithm SHA256   # Windows
```

On Windows, compare the printed hash with the zip's line in `SHA256SUMS`. A checksum proves the file is exactly the one published with the release, so a damaged or swapped download is caught. It can't protect against someone who controls the GitHub repository itself, since they could replace both files.

## Managing the service

```bash
systemctl --user status toggle_keys_notifier.service     # status
systemctl --user restart toggle_keys_notifier.service    # restart
systemctl --user disable --now toggle_keys_notifier.service  # stop and disable autostart (or use "Start at login" in the menu)
journalctl --user -u toggle_keys_notifier.service -f      # logs
```

If you installed with `--no-service`, start the app by hand with `toggle-keys-notifier`, or add that command to your desktop's autostart settings.

## Uninstalling

```bash
sudo /opt/toggle_keys_notifier/install.sh --uninstall
```

If you used a custom `--prefix`, pass it again together with `--uninstall`.

## Migrating from the old manual setup

If you set the notifier up by hand with the steps in older versions of this README, clean up as follows:

1. Run `sudo visudo` and remove the `... NOPASSWD: ... /opt/scripts/toggle_keys_notifier/main.py` line.
2. Delete `/opt/scripts/toggle_keys_notifier`.
3. Run `./install.sh`. It overwrites `~/.config/systemd/user/toggle_keys_notifier.service` with the new service.

## Troubleshooting

- **No notification appears.** Check the logs with `journalctl --user -u toggle_keys_notifier.service`. If you see `couldn't connect to display`, your session did not pass `DISPLAY` to systemd. Reinstall with `./install.sh --display :1`, using the value of `echo $DISPLAY` from your terminal.
- **How the state is read.** The notifier doesn't read key presses. It watches the keyboard lights in `/sys/class/leds` (every 50 ms) and shows a popup when one changes, so the popup always shows the real state.
  - A lock key turns **on** when you press it, but **off** only when you release it (standard X11/Wayland keyboard behaviour). The "off" popup therefore appears as you let go of the key.
  - If no popup appears, check that `ls /sys/class/leds | grep lock` lists your keyboard. A key without such an entry can't be watched.
- **Automatic updates fail with `sudo: a password is required`.** Make sure `/etc/sudoers` includes `@includedir /etc/sudoers.d`. Then run the installer again.

## Contributing

Bug reports, tests on other desktops and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for how to run the app from the source code and how the code is organised.

## License

This project is licensed under the [MIT License](LICENSE).

Third-party works keep their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). This includes the 👍🫰 image (`icons/final/thumbs.png`), made from Google's Noto Color Emoji font (SIL Open Font License 1.1), and the Python packages the installer downloads.

## Feedback

If you have any feedback, please reach out to me at [muhammetsarican@gmail.com](mailto:muhammetsarican@gmail.com)

## Authors

- [@muhammetsarican](https://www.github.com/muhammetsarican)

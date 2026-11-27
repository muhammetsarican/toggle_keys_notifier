# Toggle Keys Notifier

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Toggle keys notifier is a gui app that shows you a box when toggle keys opened or closed

# Windows

### _Coming Soon..._

# Linux

## Requirements

- A Linux desktop running X11, or Wayland with XWayland
- `sudo` and Python 3. The installer pulls in everything else (Python venv, Tk, `kbd`)
- systemd, if you want the notifier to start automatically at login

The installer supports these package managers: **apt** (Debian, Ubuntu, Mint, Pop!_OS), **dnf/yum** (Fedora, RHEL, Rocky, Alma), **pacman** (Arch, Manjaro, EndeavourOS) and **zypper** (openSUSE). On other distributions, install the packages yourself and run the script with `--skip-deps`.

## Installation

### Quick install (one command)

Run this as your normal user. The script asks for your sudo password when it needs it.

```bash
curl -fsSL https://raw.githubusercontent.com/muhammetsarican/toggle_keys_notifier/main/install.sh | bash
```

To pass installer options, add `bash -s --` and then the options:

```bash
curl -fsSL https://raw.githubusercontent.com/muhammetsarican/toggle_keys_notifier/main/install.sh | bash -s -- --no-service
```

The script downloads the latest version of the project into a temporary folder, installs it, and then deletes the temporary folder. Use `wget -qO-` instead of `curl -fsSL` if you prefer wget.

> Piping a script into `bash` runs it immediately. If you'd like to read it first, download it, look through it, then run it:
>
> ```bash
> curl -fsSLO https://raw.githubusercontent.com/muhammetsarican/toggle_keys_notifier/main/install.sh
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

1. Installs the system packages: Python 3, `venv`, `tkinter` and `kbd`.
2. Copies the app to `/opt/toggle_keys_notifier` (owned by root).
3. Creates a virtual environment in `/opt/toggle_keys_notifier/venv` and installs the packages in [`requirements.txt`](requirements.txt).
4. Creates the `toggle-keys-notifier` launcher (linked into `/usr/local/bin`).
5. Adds the sudo rule `/etc/sudoers.d/toggle_keys_notifier`. It lets your user run **only** the notifier as root without a password. Root is needed because the `keyboard` library reads `/dev/input` directly.
6. Installs, enables and starts the systemd **user** service `toggle_keys_notifier.service`, so the notifier starts at every login.

### Installer options

| Option            | Description                                                                   |
| ----------------- | ----------------------------------------------------------------------------- |
| `--prefix DIR`    | Install directory (default: `/opt/toggle_keys_notifier`)                      |
| `--user NAME`     | Desktop user that runs the notifier (default: the user that invoked `sudo`)   |
| `--display VALUE` | Display to use when the session does not set one (default: current `$DISPLAY` or `:0`) |
| `--skip-deps`     | Do not install system packages                                                |
| `--no-service`    | Do not install the systemd user service                                       |
| `--uninstall`     | Remove everything the installer added                                         |
| `-h`, `--help`    | Show help                                                                     |

### Updating

Run the quick install command again, or pull the latest changes in your clone and run the installer:

```bash
git pull
./install.sh
```

### Managing the service

```bash
systemctl --user status toggle_keys_notifier.service     # status
systemctl --user restart toggle_keys_notifier.service    # restart
systemctl --user disable --now toggle_keys_notifier.service  # stop and disable autostart
journalctl --user -u toggle_keys_notifier.service -f      # logs
```

If you installed with `--no-service`, start the app by hand with `toggle-keys-notifier`, or add that command to your desktop's autostart settings.

### Uninstalling

```bash
sudo /opt/toggle_keys_notifier/install.sh --uninstall
```

If you used a custom `--prefix`, pass it again together with `--uninstall`.

### Migrating from the old manual setup

If you set the notifier up by hand with the steps in older versions of this README, clean up as follows:

1. Run `sudo visudo` and remove the `... NOPASSWD: ... /opt/scripts/toggle_keys_notifier/main.py` line.
2. Delete `/opt/scripts/toggle_keys_notifier`.
3. Run `./install.sh`. It overwrites `~/.config/systemd/user/toggle_keys_notifier.service` with the new service.

### Troubleshooting

- **No notification appears.** Check the logs with `journalctl --user -u toggle_keys_notifier.service`. If you see `couldn't connect to display`, your session did not pass `DISPLAY` to systemd. Reinstall with `./install.sh --display :1`, using the value of `echo $DISPLAY` from your terminal.
- **`sudo: a password is required`.** Make sure `/etc/sudoers` includes `@includedir /etc/sudoers.d`. Then run the installer again.

## License

This project is licensed under the [MIT License](LICENSE).

## Feedback

If you have any feedback, please reach out to me at [muhammetsarican.com](mailto:muhammetsarican.info@gmail.com)

## Authors

- [@muhammetsarican](https://www.github.com/muhammetsarican)

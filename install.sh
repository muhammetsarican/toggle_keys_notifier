#!/usr/bin/env bash
#
# Toggle Keys Notifier - Linux installer
#
# Installs the app system-wide, creates a Python virtual environment with its
# dependencies and registers a systemd user service so the notifier starts
# automatically at login. The notifier runs as the normal user (it only reads
# the lock key state from the keyboard LEDs). It also installs the menu window
# (Settings / About) and enables OTA updates (see updater.py): the desktop user
# gets password-less sudo for *only* the updater command, which installs updates.
#
# Usage:
#   ./install.sh [options]
#   curl -fsSL https://github.com/muhammetsarican/toggle_keys_notifier/releases/latest/download/install.sh | bash
#   curl -fsSL https://github.com/muhammetsarican/toggle_keys_notifier/releases/latest/download/install.sh | bash -s -- [options]
#   curl -fsSL https://github.com/muhammetsarican/toggle_keys_notifier/releases/latest/download/install.sh | bash -s -- --version 1.9.0
#
# Downloads come from the latest GitHub release and are checked against its SHA256SUMS
# (set TKN_REF=<branch> to install an unverified branch instead).
#
# Options:
#   --prefix DIR      Install directory (default: /opt/toggle_keys_notifier)
#   --user NAME       Desktop user that runs the notifier (default: the user who ran sudo)
#   --display VALUE   Fallback X display if the session does not provide one (default: current $DISPLAY or :0)
#   --skip-deps       Do not install system packages with the distro package manager
#   --no-service      Do not install/enable the systemd user service
#   --no-start        Install/enable the service but do not (re)start it (used by OTA updates)
#   --update          Update an existing install to the latest version (keeps its install options)
#   --version VERSION Install (or with --update: switch to) this release instead of the latest,
#                     e.g. --version 1.9.0. The install then stays on it: no automatic updates
#                     until you run --update without --version.
#   --uninstall       Remove everything this script installed
#   -h, --help        Show this help
#
set -euo pipefail

APP_NAME="toggle_keys_notifier"
SERVICE_NAME="${APP_NAME}.service"
SUDOERS_FILE="/etc/sudoers.d/${APP_NAME}"
BIN_LINK="/usr/local/bin/toggle-keys-notifier"
MENU_LINK="/usr/local/bin/toggle-keys-notifier-menu"
TRANSLATE_LINK="/usr/local/bin/toggle-keys-notifier-translate"
DESKTOP_FILE="/usr/local/share/applications/toggle-keys-notifier.desktop"
TRANSLATE_DESKTOP_FILE="/usr/local/share/applications/toggle-keys-notifier-translate.desktop"
# Names used by versions before the menu window (removed on install/uninstall).
LEGACY_FILES=(
    "/usr/local/bin/toggle-keys-notifier-settings"
    "/usr/local/share/applications/toggle-keys-notifier-settings.desktop"
)
REPO_URL="${TKN_REPO_URL:-https://github.com/muhammetsarican/toggle_keys_notifier}"
# "release": the latest GitHub release, verified with its SHA256SUMS (default).
# Any other value: that branch or tag, downloaded without a checksum (for testing).
REPO_REF="${TKN_REF:-release}"
# Installs from before checksums followed "main"; they now follow releases.
[[ "$REPO_REF" == "main" ]] && REPO_REF="release"

PREFIX="/opt/${APP_NAME}"
TARGET_USER=""
FALLBACK_DISPLAY="${DISPLAY:-}"
SKIP_DEPS=0
NO_SERVICE=0
NO_START=0
UPDATE=0
UNINSTALL=0
REQ_VERSION=""   # --version: install / switch to this release and stay on it

info()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn()  { printf '\033[1;33mwarning:\033[0m %s\n' "$*" >&2; }
die()   { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

usage() { sed -n '3,/^set -euo/{/^set -euo/d;s/^# \{0,1\}//;p}' "$0"; }

# --------------------------------------------------------------------------- #
# Bootstrap: when piped from curl there are no project files next to the
# script, so download the project and run the installer from that copy.
# Releases are verified with the SHA-256 checksums published with them.
# --------------------------------------------------------------------------- #
download() {  # download URL FILE
    if command -v curl >/dev/null; then
        curl -fsSL "$1" -o "$2"
    elif command -v wget >/dev/null; then
        wget -qO "$2" "$1"
    else
        die "curl or wget is required to download the project."
    fi
}

sha256_of() {  # sha256_of FILE
    if command -v sha256sum >/dev/null; then
        sha256sum "$1" | cut -d' ' -f1
    else
        python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$1"
    fi
}

# --version and --update are needed before the full option parsing, to decide what to download.
early_update=0
prev_arg=""
for arg in "$@"; do
    [[ "$prev_arg" == "--version" ]] && REQ_VERSION="$arg"
    [[ "$arg" == "--update" ]] && early_update=1
    prev_arg="$arg"
done
REQ_VERSION="${REQ_VERSION#v}"
[[ -z "$REQ_VERSION" || "$REQ_VERSION" =~ ^[0-9]+(\.[0-9]+){0,3}$ ]] || die "invalid --version '$REQ_VERSION' (example: --version 1.9.0)."
[[ -n "$REQ_VERSION" && "$REPO_REF" != "release" ]] && die "--version installs a release; it cannot be combined with TKN_REF=$REPO_REF."

SCRIPT_PATH="${BASH_SOURCE[0]:-}"
SCRIPT_DIR="$(dirname "${SCRIPT_PATH:-.}")"
local_version="$(cat "${SCRIPT_DIR}/VERSION" 2>/dev/null || true)"
# Download the project when this script runs on its own (piped from curl), or when another
# release was asked for with --version (except for --update, which leaves it to the updater).
if [[ -z "$SCRIPT_PATH" || ! -f "$SCRIPT_PATH" || ! -f "${SCRIPT_DIR}/main.py" ]] \
        || [[ -n "$REQ_VERSION" && $early_update -eq 0 && "$local_version" != "$REQ_VERSION" ]]; then
    tmp_dir="$(mktemp -d)"
    trap 'rm -rf "$tmp_dir"' EXIT
    if [[ "$REPO_REF" == "release" ]]; then
        if [[ -n "$REQ_VERSION" ]]; then
            sums_url="${REPO_URL}/releases/download/v${REQ_VERSION}/SHA256SUMS"
            info "Downloading the checksums of release ${REQ_VERSION}..."
            download "$sums_url" "$tmp_dir/SHA256SUMS" \
                || die "could not download $sums_url (does release v${REQ_VERSION} exist and have checksums? They exist from 1.9.0 on.)"
        else
            sums_url="${REPO_URL}/releases/latest/download/SHA256SUMS"
            info "Downloading the checksums of the latest release..."
            download "$sums_url" "$tmp_dir/SHA256SUMS" \
                || die "could not download $sums_url (has a release with checksums been published?)"
        fi
        # Line for the Linux archive: "<sha256>  toggle-keys-notifier-<version>.tar.gz"
        read -r expected archive_name < <(awk '{ sub(/^\*/, "", $2) }
            $1 ~ /^[0-9a-f]{64}$/ && $2 ~ /^toggle-keys-notifier-[0-9]+(\.[0-9]+)*\.tar\.gz$/ { print $1, $2; exit }' \
            "$tmp_dir/SHA256SUMS") || true
        [[ -n "${archive_name:-}" ]] || die "the latest release's SHA256SUMS does not list a Linux archive."
        release_version="${archive_name#toggle-keys-notifier-}"
        release_version="${release_version%.tar.gz}"
        [[ -z "$REQ_VERSION" || "$release_version" == "$REQ_VERSION" ]] \
            || die "release v${REQ_VERSION} lists ${archive_name} instead of version ${REQ_VERSION}."
        archive_url="${REPO_URL}/releases/download/v${release_version}/${archive_name}"
        info "Downloading Toggle Keys Notifier ${release_version}..."
        download "$archive_url" "$tmp_dir/src.tar.gz" || die "download failed: $archive_url"
        actual="$(sha256_of "$tmp_dir/src.tar.gz")"
        [[ "$actual" == "$expected" ]] \
            || die "checksum mismatch for ${archive_name}: expected ${expected}, got ${actual}. Nothing was installed."
        info "Checksum OK (SHA-256 ${actual})."
    else
        warn "Installing from '${REPO_REF}': branches have no published checksum, so this download is NOT verified."
        archive_url="${REPO_URL}/archive/${REPO_REF}.tar.gz"
        info "Downloading Toggle Keys Notifier ($REPO_REF) from $REPO_URL..."
        download "$archive_url" "$tmp_dir/src.tar.gz" || die "download failed: $archive_url"
    fi
    mkdir "$tmp_dir/src"
    tar -xzf "$tmp_dir/src.tar.gz" -C "$tmp_dir/src" --strip-components=1 || die "could not extract $archive_url"
    [[ -f "$tmp_dir/src/install.sh" ]] || die "install.sh not found in the downloaded archive."
    status=0
    bash "$tmp_dir/src/install.sh" ${1+"$@"} </dev/null || status=$?
    exit "$status"
fi
SRC_DIR="$(cd "$(dirname "$SCRIPT_PATH")" && pwd)"

ORIG_ARGS=("$@")
while [[ $# -gt 0 ]]; do
    case "$1" in
        --prefix)     PREFIX="${2:?--prefix needs a value}"; shift 2 ;;
        --user)       TARGET_USER="${2:?--user needs a value}"; shift 2 ;;
        --display)    FALLBACK_DISPLAY="${2:?--display needs a value}"; shift 2 ;;
        --skip-deps)  SKIP_DEPS=1; shift ;;
        --no-service) NO_SERVICE=1; shift ;;
        --no-start)   NO_START=1; shift ;;
        --update)     UPDATE=1; shift ;;
        --version)    REQ_VERSION="${2:?--version needs a value}"; REQ_VERSION="${REQ_VERSION#v}"; shift 2 ;;
        --uninstall)  UNINSTALL=1; shift ;;
        -h|--help)    usage; exit 0 ;;
        *)            die "unknown option: $1 (see --help)" ;;
    esac
done

[[ "$(uname -s)" == "Linux" ]] || die "this installer only supports Linux."
[[ $UPDATE -eq 1 && $UNINSTALL -eq 1 ]] && die "--update and --uninstall cannot be used together."

# Re-run as root, remembering the invoking user's display (sudo strips $DISPLAY).
if [[ $EUID -ne 0 ]]; then
    command -v sudo >/dev/null || die "please run this script as root."
    info "Root privileges are required, re-running with sudo..."
    extra=()
    [[ -n "$FALLBACK_DISPLAY" && ! " ${ORIG_ARGS[*]} " =~ " --display " ]] && extra=(--display "$FALLBACK_DISPLAY")
    # `env` carries the repository settings across sudo, which would otherwise drop them.
    exec sudo env TKN_REPO_URL="$REPO_URL" TKN_REF="$REPO_REF" \
        bash "$0" ${ORIG_ARGS[@]+"${ORIG_ARGS[@]}"} ${extra[@]+"${extra[@]}"}
fi

PREFIX="${PREFIX%/}"
[[ "$PREFIX" == /* ]] || die "--prefix must be an absolute path."
[[ "$PREFIX" =~ ^/[A-Za-z0-9._/-]+$ ]] || die "--prefix may only contain letters, digits, '.', '_', '-' and '/'."
[[ -z "$FALLBACK_DISPLAY" || "$FALLBACK_DISPLAY" =~ ^[A-Za-z0-9._:-]+$ ]] || die "invalid --display value: $FALLBACK_DISPLAY"
[[ "$REPO_URL" =~ ^https://[A-Za-z0-9._/-]+$ && "$REPO_REF" =~ ^[A-Za-z0-9._/-]+$ ]] || die "invalid TKN_REPO_URL / TKN_REF."
VENV_DIR="${PREFIX}/venv"
VENV_PY="${VENV_DIR}/bin/python"
LAUNCHER="${PREFIX}/toggle-keys-notifier"
MENU_LAUNCHER="${PREFIX}/toggle-keys-notifier-menu"
TRANSLATE_LAUNCHER="${PREFIX}/toggle-keys-notifier-translate"
MARKER="${PREFIX}/.toggle_keys_notifier_install"
INSTALL_CONF="${PREFIX}/install.conf"

# Value of KEY from the install.conf of an existing install.
conf_get() { sed -n "s/^$1=//p" "$INSTALL_CONF" 2>/dev/null | head -n 1; }

if [[ $UPDATE -eq 1 ]]; then
    [[ -f "$MARKER" && -f "$INSTALL_CONF" && -f "${PREFIX}/updater.py" && -x "$VENV_PY" ]] \
        || die "no updatable install found in $PREFIX. Install first (run without --update), or pass the --prefix you installed to."
    # Update the user the app was installed for, unless --user is given.
    TARGET_USER="${TARGET_USER:-$(conf_get TARGET_USER)}"
fi

TARGET_USER="${TARGET_USER:-${SUDO_USER:-}}"
[[ -n "$TARGET_USER" && "$TARGET_USER" != "root" ]] \
    || die "could not determine the desktop user. Run the script as your normal user, or pass --user NAME."
id "$TARGET_USER" >/dev/null 2>&1 || die "user '$TARGET_USER' does not exist."
TARGET_UID="$(id -u "$TARGET_USER")"
TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
UNIT_DIR="${TARGET_HOME}/.config/systemd/user"
UNIT_FILE="${UNIT_DIR}/${SERVICE_NAME}"
FALLBACK_DISPLAY="${FALLBACK_DISPLAY:-:0}"

# Run `systemctl --user` as the target user. Returns non-zero if their user manager is not running.
user_systemctl() {
    [[ -S "/run/user/${TARGET_UID}/bus" ]] || return 1
    runuser -u "$TARGET_USER" -- env \
        XDG_RUNTIME_DIR="/run/user/${TARGET_UID}" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/${TARGET_UID}/bus" \
        systemctl --user "$@"
}

# --------------------------------------------------------------------------- #
# Update (uses the installed updater: version check, saved options, rollback)
# --------------------------------------------------------------------------- #
if [[ $UPDATE -eq 1 ]]; then
    old_version="$(cat "${PREFIX}/VERSION" 2>/dev/null || echo unknown)"
    if [[ -n "$REQ_VERSION" ]]; then
        info "Switching to release $REQ_VERSION (installed: $old_version)..."
    else
        info "Checking for updates (installed: $old_version)..."
    fi
    "$VENV_PY" "${PREFIX}/updater.py" --from-installer ${REQ_VERSION:+--version "$REQ_VERSION"} \
        || die "update failed; the installed version ($old_version) was kept."
    new_version="$(cat "${PREFIX}/VERSION" 2>/dev/null || echo unknown)"
    if [[ "$new_version" == "$old_version" ]]; then
        info "Installed version unchanged ($old_version)."
        exit 0
    fi
    if [[ "$(conf_get NO_SERVICE)" != "1" && -f "$UNIT_FILE" ]] && user_systemctl restart "$SERVICE_NAME"; then
        info "Service restarted."
    else
        warn "Restart the notifier to use the new version (e.g. log out and in, or run: toggle-keys-notifier)."
    fi
    info "Updated Toggle Keys Notifier $old_version -> $new_version."
    exit 0
fi

# --------------------------------------------------------------------------- #
# Uninstall
# --------------------------------------------------------------------------- #
if [[ $UNINSTALL -eq 1 ]]; then
    info "Uninstalling Toggle Keys Notifier for user '$TARGET_USER'..."
    if [[ -f "$UNIT_FILE" ]]; then
        user_systemctl disable --now "$SERVICE_NAME" 2>/dev/null || true
        rm -f "$UNIT_FILE"
        user_systemctl daemon-reload 2>/dev/null || true
        info "Removed systemd user service."
    fi
    rm -f "$SUDOERS_FILE" && info "Removed $SUDOERS_FILE."
    # The translator shortcut set from the menu (KDE / GNOME), in the user's session.
    if [[ -x "$VENV_PY" && -f "${PREFIX}/system_shortcut.py" ]]; then
        runuser -u "$TARGET_USER" -- env HOME="$TARGET_HOME" \
            XDG_RUNTIME_DIR="/run/user/${TARGET_UID}" \
            DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/${TARGET_UID}/bus" \
            "$VENV_PY" "${PREFIX}/system_shortcut.py" --remove 2>/dev/null || true
    fi
    for link in "$BIN_LINK" "$MENU_LINK" "$TRANSLATE_LINK"; do
        [[ -L "$link" ]] && rm -f "$link"
    done
    rm -f "$DESKTOP_FILE" "$TRANSLATE_DESKTOP_FILE" "${LEGACY_FILES[@]}"
    if [[ -f "$MARKER" ]]; then
        rm -rf "$PREFIX"
        info "Removed $PREFIX."
    fi
    # Backup left behind by an interrupted OTA update.
    [[ -f "${PREFIX}.bak/.toggle_keys_notifier_install" ]] && rm -rf "${PREFIX}.bak"
    rm -f "${PREFIX}.lock"
    info "Done."
    exit 0
fi

# --------------------------------------------------------------------------- #
# 1. System dependencies
# --------------------------------------------------------------------------- #
install_system_deps() {
    if command -v apt-get >/dev/null; then
        info "Installing system packages with apt..."
        DEBIAN_FRONTEND=noninteractive apt-get update
        DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv python3-pip python3-tk
    elif command -v dnf >/dev/null; then
        info "Installing system packages with dnf..."
        dnf install -y python3 python3-pip python3-tkinter
    elif command -v yum >/dev/null; then
        info "Installing system packages with yum..."
        yum install -y python3 python3-pip python3-tkinter
    elif command -v pacman >/dev/null; then
        info "Installing system packages with pacman..."
        pacman -S --needed --noconfirm python python-pip tk
    elif command -v zypper >/dev/null; then
        info "Installing system packages with zypper..."
        zypper --non-interactive install python3 python3-pip python3-tk
    else
        warn "Unsupported package manager. Please install manually: Python 3 (with venv) and Tk for Python (tkinter)."
    fi
}

# Optional: tray icon support (AppIndicator). Not fatal if a package is missing.
install_tray_deps() {
    info "Installing tray icon and Translate button support (GTK 3, AppIndicator)..."
    if command -v apt-get >/dev/null; then
        DEBIAN_FRONTEND=noninteractive apt-get install -y python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1
    elif command -v dnf >/dev/null; then
        dnf install -y python3-gobject gtk3 libayatana-appindicator-gtk3
    elif command -v yum >/dev/null; then
        yum install -y python3-gobject gtk3 libayatana-appindicator-gtk3
    elif command -v pacman >/dev/null; then
        pacman -S --needed --noconfirm python-gobject gtk3 libayatana-appindicator
    elif command -v zypper >/dev/null; then
        zypper --non-interactive install python3-gobject typelib-1_0-Gtk-3_0 typelib-1_0-AyatanaAppIndicator3-0_1
    else
        return 1
    fi
}

if [[ $SKIP_DEPS -eq 0 ]]; then
    install_system_deps
    install_tray_deps || warn "Could not install tray icon support; the app works without the tray icon."
else
    info "Skipping system package installation (--skip-deps)."
fi

command -v python3 >/dev/null || die "python3 not found."
python3 -c 'import tkinter' 2>/dev/null || die "Python tkinter module is missing. Install your distro's python3-tk / tk package."
python3 -c 'import venv, ensurepip' 2>/dev/null || die "Python venv module is missing. Install your distro's python3-venv package."

# --------------------------------------------------------------------------- #
# 2. Copy application files (root-owned so the sudo rule for the updater cannot be abused)
# --------------------------------------------------------------------------- #
info "Installing application files to $PREFIX..."
if [[ -d "$PREFIX" && ! -f "$MARKER" && -n "$(ls -A "$PREFIX")" ]]; then
    die "$PREFIX is not empty and was not created by this installer. Choose another --prefix."
fi
# Version being replaced (empty on a fresh install), to tell the notifier it was updated.
previous_version=""
[[ -f "$MARKER" ]] && previous_version="$(cat "${PREFIX}/VERSION" 2>/dev/null || true)"
if [[ "$SRC_DIR" != "$PREFIX" ]]; then
    rm -rf "$PREFIX"
    mkdir -p "$PREFIX"
    tar -C "$SRC_DIR" \
        --exclude=.git --exclude='__pycache__' --exclude='*.pyc' --exclude=venv --exclude=.venv \
        --exclude=.updated_from \
        -cf - . | tar -C "$PREFIX" --no-same-owner -xf -
fi
touch "$MARKER"
new_version="$(cat "${PREFIX}/VERSION" 2>/dev/null || true)"
if [[ -n "$previous_version" && -n "$new_version" && "$previous_version" != "$new_version" ]]; then
    # Read (and removed) by the notifier on its next start to show an "Updated" popup.
    printf '%s\n' "$previous_version" > "${PREFIX}/.updated_from"
fi

# Install options, read by the OTA updater (updater.py) to re-run this script on update.
cat > "$INSTALL_CONF" <<EOF
# Generated by install.sh - used by OTA updates. Do not edit.
PREFIX=${PREFIX}
TARGET_USER=${TARGET_USER}
FALLBACK_DISPLAY=${FALLBACK_DISPLAY}
NO_SERVICE=${NO_SERVICE}
PINNED_VERSION=${REQ_VERSION}
REPO_URL=${REPO_URL}
REPO_REF=${REPO_REF}
EOF

# --------------------------------------------------------------------------- #
# 3. Python virtual environment
# --------------------------------------------------------------------------- #
info "Creating Python virtual environment in $VENV_DIR..."
rm -rf "$VENV_DIR"
# --system-site-packages: lets the tray icon use the distro's GObject / AppIndicator bindings.
python3 -m venv --system-site-packages "$VENV_DIR"
"$VENV_PY" -m pip install --disable-pip-version-check --quiet --upgrade pip
"$VENV_PY" -m pip install --disable-pip-version-check --quiet -r "${PREFIX}/requirements.txt"

# --------------------------------------------------------------------------- #
# 4. Launcher scripts and menu entry
# --------------------------------------------------------------------------- #
info "Creating launcher $LAUNCHER..."
cat > "$LAUNCHER" <<EOF
#!/bin/sh
# Generated by install.sh - starts Toggle Keys Notifier as the current (normal) user.
export DISPLAY="\${DISPLAY:-${FALLBACK_DISPLAY}}"
exec "${VENV_PY}" "${PREFIX}/main.py"
EOF

cat > "$MENU_LAUNCHER" <<EOF
#!/bin/sh
# Generated by install.sh - opens the menu (Settings / About) as the current (normal) user.
exec "${VENV_PY}" "${PREFIX}/menu.py" "\$@"
EOF

cat > "$TRANSLATE_LAUNCHER" <<EOF
#!/bin/sh
# Generated by install.sh - translates the selected text; bind it to a keyboard shortcut.
exec "${VENV_PY}" "${PREFIX}/translate.py" "\$@"
EOF

chown -R root:root "$PREFIX"
chmod -R u=rwX,go=rX "$PREFIX"
chmod 755 "$LAUNCHER" "$MENU_LAUNCHER" "$TRANSLATE_LAUNCHER"
ln -sf "$LAUNCHER" "$BIN_LINK"
ln -sf "$MENU_LAUNCHER" "$MENU_LINK"
ln -sf "$TRANSLATE_LAUNCHER" "$TRANSLATE_LINK"
rm -f "${LEGACY_FILES[@]}"

mkdir -p "$(dirname "$DESKTOP_FILE")"
cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Toggle Keys Notifier
Comment=Settings and information for the toggle keys notifier
Exec=${MENU_LAUNCHER}
Icon=${PREFIX}/icons/final/light/default.png
Terminal=false
Categories=Utility;
Actions=about;

[Desktop Action about]
Name=About
Exec=${MENU_LAUNCHER} --about
EOF
# Separate entry so a keyboard shortcut can be bound to it (KDE: System Settings > Shortcuts).
cat > "$TRANSLATE_DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Toggle Keys Notifier: Translate selection
Comment=Translate the selected text and copy the translation
Exec=${TRANSLATE_LAUNCHER}
Icon=${PREFIX}/icons/final/light/default.png
Terminal=false
NoDisplay=false
Categories=Utility;
EOF
chmod 644 "$DESKTOP_FILE" "$TRANSLATE_DESKTOP_FILE"

# --------------------------------------------------------------------------- #
# 5. sudoers rule: only the automatic updater, no password (it installs updates as root)
# --------------------------------------------------------------------------- #
info "Writing sudo rule $SUDOERS_FILE..."
if ! grep -Eqs '^[@#]includedir[[:space:]]+/etc/sudoers.d' /etc/sudoers; then
    warn "/etc/sudoers does not include /etc/sudoers.d; add '@includedir /etc/sudoers.d' with visudo."
fi
tmp_sudoers="$(mktemp)"
trap 'rm -f "$tmp_sudoers"' EXIT
cat > "$tmp_sudoers" <<EOF
# Managed by toggle_keys_notifier install.sh - remove with: install.sh --uninstall
Cmnd_Alias TOGGLE_KEYS_NOTIFIER_UPDATE = ${VENV_PY} ${PREFIX}/updater.py --auto
Defaults!TOGGLE_KEYS_NOTIFIER_UPDATE !requiretty
${TARGET_USER} ALL=(root) NOPASSWD: TOGGLE_KEYS_NOTIFIER_UPDATE
EOF
visudo -cf "$tmp_sudoers" >/dev/null || die "generated sudoers file is invalid; nothing was changed in /etc/sudoers.d."
install -m 0440 -o root -g root "$tmp_sudoers" "$SUDOERS_FILE"

# --------------------------------------------------------------------------- #
# 6. systemd user service
# --------------------------------------------------------------------------- #
if [[ $NO_SERVICE -eq 1 ]]; then
    info "Skipping systemd service (--no-service). Start the app with: toggle-keys-notifier"
elif ! command -v systemctl >/dev/null; then
    warn "systemd not found; skipping service. Add 'toggle-keys-notifier' to your desktop's autostart instead."
else
    info "Installing systemd user service $UNIT_FILE..."
    # Keep "Start at login" switched off if the user turned it off (on reinstall / update).
    keep_disabled=0
    [[ -f "$UNIT_FILE" && ! -e "${UNIT_DIR}/default.target.wants/${SERVICE_NAME}" ]] && keep_disabled=1
    runuser -u "$TARGET_USER" -- mkdir -p "$UNIT_DIR"
    cat > "$UNIT_FILE" <<EOF
[Unit]
Description=Toggle Keys Notifier
After=graphical-session.target

[Service]
Type=simple
ExecStart=${LAUNCHER}
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
EOF
    chown "$TARGET_USER:" "$UNIT_FILE"
    chmod 644 "$UNIT_FILE"

    if user_systemctl daemon-reload; then
        if [[ $keep_disabled -eq 1 ]]; then
            info "Start at login stays off (turned off in the menu)."
        else
            user_systemctl enable "$SERVICE_NAME" >/dev/null 2>&1 || warn "could not enable $SERVICE_NAME."
        fi
        if [[ $NO_START -eq 1 ]]; then
            info "Service enabled (not restarted, --no-start)."
        else
            user_systemctl restart "$SERVICE_NAME" || warn "service failed to start; check: journalctl --user -u $SERVICE_NAME"
            info "Service enabled and started."
        fi
    else
        warn "The systemd user manager of '$TARGET_USER' is not running (not logged in?)."
        warn "After logging in, run: systemctl --user daemon-reload && systemctl --user enable --now $SERVICE_NAME"
    fi
fi

info "Toggle Keys Notifier $(cat "${PREFIX}/VERSION" 2>/dev/null) installed successfully."
cat <<EOF

  Install dir : $PREFIX
  Launcher    : $BIN_LINK
  Menu        : $MENU_LINK (also in your app menu as "Toggle Keys Notifier")
  Translate   : $TRANSLATE_LINK (bind it to a keyboard shortcut)
  Sudo rule   : $SUDOERS_FILE
  Service     : $( [[ $NO_SERVICE -eq 1 ]] && echo "not installed" || echo "$UNIT_FILE" )

  Logs        : journalctl --user -u $SERVICE_NAME -f
  Update      : sudo $PREFIX/install.sh --update --prefix $PREFIX
  Uninstall   : sudo $PREFIX/install.sh --uninstall --prefix $PREFIX
EOF

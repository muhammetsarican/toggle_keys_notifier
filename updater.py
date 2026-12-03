"""Over-the-air (OTA) updates for Linux installs made with install.sh.

The running notifier compares the installed VERSION with the latest GitHub release
shortly after start-up and then periodically. Every release publishes a SHA256SUMS
file; it gives the latest version and the SHA-256 of its Linux archive. When a newer
version exists, the archive is downloaded, checked against that checksum (a mismatch
stops the update, nothing is installed), its install.sh is re-run with the original
install options, and the notifier restarts itself in place on the new code.

Installs that follow a branch instead (TKN_REF=<branch>) are updated from that branch's
archive, which has no published checksum.

Run `python updater.py --check` to only print the installed/latest versions.
"""
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request

import app_config

FIRST_CHECK_DELAY = 60          # seconds after start-up
CHECK_INTERVAL = 6 * 60 * 60    # seconds between checks
HTTP_TIMEOUT = 30
INSTALL_TIMEOUT = 15 * 60


def read_install_conf():
    """install.conf is written by install.sh into the (root-owned) install dir."""
    conf = {}
    try:
        with open(app_config.INSTALL_CONF) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    conf[key.strip()] = value.strip()
    except OSError:
        return None
    required = ("PREFIX", "TARGET_USER", "REPO_URL", "REPO_REF")
    return conf if all(conf.get(k) for k in required) else None


def parse_version(value):
    return tuple(int(part) for part in re.findall(r"\d+", value)) or (0,)


def _raw_file_url(conf, name):
    repo = conf["REPO_URL"].rstrip("/")
    match = re.match(r"^https://github\.com/([^/]+)/([^/]+?)(?:\.git)?$", repo)
    if match:
        owner, name_ = match.groups()
        return f"https://raw.githubusercontent.com/{owner}/{name_}/{conf['REPO_REF']}/{name}"
    return f"{repo}/raw/{conf['REPO_REF']}/{name}"


def _http_get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "toggle-keys-notifier-updater"})
    with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
        return response.read()


# "release" = the latest GitHub release (verified). "main" = installs from before checksums,
# which followed the main branch; they now follow releases too.
RELEASE_REFS = ("release", "main")
SUMS_NAME = "SHA256SUMS"
# "<sha256>  toggle-keys-notifier-<version>.tar.gz" (sha256sum output; "*" = binary mode)
ARCHIVE_LINE = re.compile(r"^([0-9a-f]{64})\s+\*?(toggle-keys-notifier-(\d+(?:\.\d+){0,3})\.tar\.gz)$")


def uses_releases(conf):
    return conf.get("REPO_REF", "release") in RELEASE_REFS


def fetch_release_info(conf):
    """(version, archive file name, sha256) of the latest release, from its SHA256SUMS."""
    repo = conf["REPO_URL"].rstrip("/")
    text = _http_get(f"{repo}/releases/latest/download/{SUMS_NAME}").decode("utf-8", "replace")
    for line in text.splitlines():
        match = ARCHIVE_LINE.match(line.strip())
        if match:
            sha256, name, version = match.groups()
            return version, name, sha256
    raise RuntimeError(f"the latest release's {SUMS_NAME} does not list a Linux archive")


def fetch_latest_version(conf):
    if uses_releases(conf):
        return fetch_release_info(conf)[0]
    latest = _http_get(_raw_file_url(conf, "VERSION")).decode("utf-8", "replace").strip()
    # Guard against error pages/captive portals being parsed as a (huge) version number.
    if not re.fullmatch(r"\d+(\.\d+){0,3}", latest):
        raise ValueError(f"unexpected remote VERSION content: {latest[:40]!r}")
    return latest


def download_source(conf, path):
    """Download the source archive to `path`; for releases, verify its SHA-256 (raises on mismatch)."""
    repo = conf["REPO_URL"].rstrip("/")
    if not uses_releases(conf):
        app_config.log(f"updating from '{conf['REPO_REF']}': branches have no checksum, not verified")
        data = _http_get(f"{repo}/archive/{conf['REPO_REF']}.tar.gz")
    else:
        version, name, expected = fetch_release_info(conf)
        data = _http_get(f"{repo}/releases/download/v{version}/{name}")
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected:
            raise RuntimeError(f"checksum mismatch for {name}: expected {expected}, got {actual}; "
                               "the update was not installed")
        app_config.log(f"checksum OK for {name} (SHA-256 {actual})")
    with open(path, "wb") as f:
        f.write(data)


def check_for_update(conf):
    """Return the newer version string, or None if the install is up to date."""
    current = app_config.get_version()
    latest = fetch_latest_version(conf)
    if parse_version(latest) > parse_version(current):
        return latest
    return None


def _safe_extract(archive_path, dest):
    with tarfile.open(archive_path, "r:gz") as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(dest, filter="data")
            return
        dest_real = os.path.realpath(dest)
        for member in tar.getmembers():
            target = os.path.realpath(os.path.join(dest, member.name))
            if not target.startswith(dest_real + os.sep) or member.issym() or member.islnk() or member.isdev():
                raise RuntimeError(f"unsafe path in update archive: {member.name}")
        tar.extractall(dest)


def perform_update(conf):
    """Download the configured branch and re-run its installer. Raises on failure."""
    import fcntl  # Linux only; imported here so the module also loads on other systems.

    # Only one update at a time (automatic OTA check vs. `install.sh --update`). The lock file
    # sits next to the install dir because the installer recreates the install dir itself.
    with open(conf["PREFIX"].rstrip("/") + ".lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("another update is already running") from None
        _perform_update_locked(conf)


def _perform_update_locked(conf):
    with tempfile.TemporaryDirectory(prefix="tkn-update-") as tmp:
        archive = os.path.join(tmp, "src.tar.gz")
        download_source(conf, archive)
        extract_dir = os.path.join(tmp, "src")
        os.mkdir(extract_dir)
        _safe_extract(archive, extract_dir)
        entries = os.listdir(extract_dir)
        src = os.path.join(extract_dir, entries[0]) if len(entries) == 1 else extract_dir
        installer = os.path.join(src, "install.sh")
        if not os.path.isfile(installer):
            raise RuntimeError("install.sh not found in the update archive")

        cmd = ["bash", installer,
               "--prefix", conf["PREFIX"],
               "--user", conf["TARGET_USER"],
               "--skip-deps", "--no-start"]
        if conf.get("FALLBACK_DISPLAY"):
            cmd += ["--display", conf["FALLBACK_DISPLAY"]]
        if conf.get("NO_SERVICE") == "1":
            cmd.append("--no-service")
        ref = "release" if uses_releases(conf) else conf["REPO_REF"]
        env = dict(os.environ, TKN_REPO_URL=conf["REPO_URL"], TKN_REF=ref)

        # The installer deletes and recreates the install dir; if it fails half-way (e.g. pip has
        # no network) the notifier would not start again. Keep a copy and roll back on failure.
        prefix = conf["PREFIX"].rstrip("/")
        backup = prefix + ".bak"
        shutil.rmtree(backup, ignore_errors=True)
        shutil.copytree(prefix, backup, symlinks=True)
        try:
            subprocess.run(cmd, check=True, env=env, stdin=subprocess.DEVNULL, timeout=INSTALL_TIMEOUT)
        except BaseException:
            app_config.log("update failed, restoring the previous version")
            shutil.rmtree(prefix, ignore_errors=True)
            os.rename(backup, prefix)
            raise
        shutil.rmtree(backup, ignore_errors=True)


def restart_in_place():
    """Replace the current process with the freshly installed notifier (same PID, same env)."""
    main_py = os.path.join(app_config.APP_DIR, "main.py")
    os.execv(sys.executable, [sys.executable, main_py])


def install_update(conf):
    """Install the latest version. The notifier runs as the desktop user, so this goes through
    the password-less sudo rule install.sh adds for exactly `<venv python> updater.py --auto`.
    (Notifiers from before 1.5.0 ran as root and install it directly.)"""
    if os.geteuid() == 0:
        perform_update(conf)
        return
    prefix = conf["PREFIX"].rstrip("/")
    cmd = ["sudo", "-n", f"{prefix}/venv/bin/python", f"{prefix}/updater.py", "--auto"]
    result = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                            timeout=INSTALL_TIMEOUT + 60)
    if result.returncode != 0:
        output = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(output[-500:] or f"updater exited with {result.returncode}")


def _update_loop(app, conf, watcher):
    time.sleep(FIRST_CHECK_DELAY)
    while True:
        if watcher.get().get("auto_update", True):
            try:
                latest = check_for_update(conf)
                if latest:
                    app_config.log(f"updating {app_config.get_version()} -> {latest}...")
                    app.updating = True
                    install_update(conf)
                    app_config.log(f"updated to {latest}, restarting")
                    restart_in_place()
            except Exception as e:  # network errors, failed installs, ...
                app.updating = False
                app_config.log("update check failed:", e)
        time.sleep(CHECK_INTERVAL)


def start_background_updates(app):
    """Start the OTA thread; only for Linux installs made by install.sh."""
    if platform.system() != "Linux":
        return
    conf = read_install_conf()
    if conf is None:
        return
    watcher = app_config.SettingsWatcher()
    threading.Thread(target=_update_loop, args=(app, conf, watcher), name="ota-updater", daemon=True).start()


def main(argv):
    """`updater.py --check` prints the versions; without it (as root) installs a newer version.
    `--auto` is used by the notifier's automatic updates (through sudo).

    Prefer `install.sh --update`, which also restarts the notifier afterwards.
    """
    conf = read_install_conf()
    if conf is None:
        return "This is not an install.sh installation (install.conf not found)."
    try:
        current = app_config.get_version()
        latest = fetch_latest_version(conf)
        print(f"installed: {current}  latest: {latest}", flush=True)
        if "--check" in argv:
            return None
        if parse_version(latest) <= parse_version(current):
            print("Already up to date.")
            return None
        if os.geteuid() != 0:
            return "Run as root to install the update."
        perform_update(conf)
    except Exception as e:
        return f"update failed: {e}"
    if "--from-installer" not in argv and "--auto" not in argv:
        print("Updated. Restart the notifier: systemctl --user restart toggle_keys_notifier.service")
    return None


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

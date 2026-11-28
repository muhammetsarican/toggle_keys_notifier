"""Short sounds for lock key changes (the "Play sound" setting).

sounds/on.wav (rising) is played when a key is switched on, sounds/off.wav (falling) when
it is switched off. Playback never blocks the UI:

- Linux: the first available player of pw-play (PipeWire), paplay (PulseAudio) or aplay (ALSA).
- Windows: winsound from the standard library.
"""
import os
import platform
import shutil
import subprocess
import threading

import app_config

SOUND_DIR = os.path.join(app_config.APP_DIR, "sounds")
LINUX_PLAYERS = (["pw-play"], ["paplay"], ["aplay", "-q"])


def sound_path(on):
    return os.path.join(SOUND_DIR, "on.wav" if on else "off.wav")


def _linux_player():
    for command in LINUX_PLAYERS:
        if shutil.which(command[0]):
            return command
    return None


def is_available():
    """Whether sounds can be played on this system."""
    if platform.system() == "Windows":
        return True
    return platform.system() == "Linux" and _linux_player() is not None


def play(on):
    """Play the sound for a key switched on (True) or off (False), in the background."""
    path = sound_path(on)
    if not os.path.isfile(path):
        return
    if platform.system() == "Windows":
        import winsound
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        return
    player = _linux_player()
    if player is None:
        return

    def run():
        try:
            subprocess.run(player + [path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10)
        except (OSError, subprocess.SubprocessError) as e:
            app_config.log("could not play sound:", e)

    threading.Thread(target=run, name="sound", daemon=True).start()

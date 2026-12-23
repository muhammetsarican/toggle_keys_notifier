"""Translate selected text (the "Translate selection" shortcut; see translate.py).

Nothing is read while you type: the text is only taken when the shortcut is pressed, from
the selection (Linux: the primary selection, i.e. the text highlighted with the mouse) or,
when nothing is selected, the clipboard. It is translated with deep-translator's
GoogleTranslator (free, no API key; the text is sent to Google Translate). Google often
refuses these keyless requests (HTTP 429, "too many requests", e.g. on a shared or flagged
IP); then the free MyMemory API (api.mymemory.translated.net, run by Translated srl) is used
instead. The translation box has a Copy button for the clipboard.

Text that is already in the target language (e.g. English with target "en") is translated
to the second language instead (e.g. Turkish), so one shortcut covers TR -> EN and EN -> TR.
"""
import json
import os
import platform
import shutil
import subprocess
import time
import urllib.parse
import urllib.request

import app_config

# Google Translate refuses longer texts in one request.
MAX_CHARS = 5000
# MyMemory accepts at most 500 bytes per request (anonymous use: about 5000 characters a day).
MYMEMORY_MAX_BYTES = 500
MYMEMORY_URL = "https://api.mymemory.translated.net/get"
HTTP_TIMEOUT = 15
TOOL_TIMEOUT = 3
GOOGLE = "Google Translate"
MYMEMORY = "MyMemory"
# When Google refuses a request, go straight to MyMemory for this long, then try Google again.
GOOGLE_RETRY_SECONDS = 3600

LANGUAGES = {
    "en": "English",
    "tr": "Turkish",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "it": "Italian",
    "pt": "Portuguese",
    "nl": "Dutch",
    "pl": "Polish",
    "ru": "Russian",
    "uk": "Ukrainian",
    "ar": "Arabic",
    "ja": "Japanese",
    "ko": "Korean",
    "zh-CN": "Chinese (Simplified)",
}


class TranslatorError(Exception):
    """A problem to show to the user (no text, network error, missing package...)."""


class _SameLanguage(Exception):
    """MyMemory: the text is already in the target language."""


# --------------------------------------------------------------------------- #
# Reading the selection / clipboard
# --------------------------------------------------------------------------- #
def _wayland():
    return platform.system() == "Linux" and bool(os.environ.get("WAYLAND_DISPLAY"))


def _run_tool(cmd):
    """stdout of a clipboard tool, or None if it is missing or has nothing to give."""
    if shutil.which(cmd[0]) is None:
        return None
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=TOOL_TIMEOUT, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", "replace")


def _read_linux(primary):
    if _wayland():
        cmd = ["wl-paste", "--no-newline", "--type", "text"]
        return _run_tool(cmd + (["--primary"] if primary else []))
    selection = "primary" if primary else "clipboard"
    text = _run_tool(["xclip", "-o", "-selection", selection])
    if text is None:
        text = _run_tool(["xsel", "--primary" if primary else "--clipboard", "--output"])
    return text


def _read_tk(widget, primary):
    try:
        if primary:
            return widget.selection_get(selection="PRIMARY")
        return widget.clipboard_get()
    except Exception:
        return None


def get_text(widget=None, clipboard_only=False):
    """(text, source) to translate: the selection if there is one, else the clipboard.

    source is "selection" or "clipboard". Raises TranslatorError when there is no text.
    widget: a Tk widget, used when no clipboard tool is available (and always on Windows).
    """
    sources = ["clipboard"] if clipboard_only or platform.system() != "Linux" else ["selection", "clipboard"]
    for source in sources:
        primary = source == "selection"
        text = _read_linux(primary) if platform.system() == "Linux" else None
        if text is None and widget is not None:
            text = _read_tk(widget, primary)
        if text and text.strip():
            return text.strip(), source
    if platform.system() == "Linux":
        raise TranslatorError("Nothing to translate. Select some text (or copy it), then press the shortcut.")
    raise TranslatorError("Nothing to translate. Copy some text (Ctrl+C), then press the shortcut.")


# --------------------------------------------------------------------------- #
# Clipboard
# --------------------------------------------------------------------------- #
def copy_to_clipboard(text, widget=None):
    """Put `text` on the clipboard. True if it stays there after this program exits.

    On Linux a helper (wl-copy / xclip / xsel) keeps serving the clipboard after we exit.
    Without one, Tk's clipboard is used: Windows keeps it, X11 only while this program runs.
    """
    if platform.system() == "Linux":
        if _wayland():
            tools = [["wl-copy", "--type", "text/plain;charset=utf-8"]]
        else:
            tools = [["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]]
        for cmd in tools:
            if shutil.which(cmd[0]) is None:
                continue
            try:
                # The tools fork into the background to serve the clipboard, so this returns quickly.
                subprocess.run(cmd, input=text.encode("utf-8"), timeout=TOOL_TIMEOUT, check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
            except (OSError, subprocess.SubprocessError):
                continue
    if widget is not None:
        widget.clipboard_clear()
        widget.clipboard_append(text)
        widget.update()
        return platform.system() == "Windows"
    return False


# --------------------------------------------------------------------------- #
# Translation
# --------------------------------------------------------------------------- #
def _normalise(text):
    return " ".join(text.casefold().split())


def _google(text, target):
    try:
        from deep_translator import GoogleTranslator
    except ImportError:
        raise TranslatorError("The deep-translator package is missing. "
                              "Install the app again (or: pip install deep-translator).") from None
    try:
        result = GoogleTranslator(source="auto", target=target).translate(text)
    except Exception as e:  # network errors, Google refusing the request (429), ...
        raise TranslatorError(f"{GOOGLE}: {type(e).__name__}") from None
    if not result:
        raise TranslatorError(f"{GOOGLE} returned no translation.")
    return result


def _mymemory(text, target):
    """Translation from MyMemory (detects the source language). Raises _SameLanguage."""
    if len(text.encode("utf-8")) > MYMEMORY_MAX_BYTES:
        raise TranslatorError(f"{MYMEMORY}: the text is too long (at most {MYMEMORY_MAX_BYTES} bytes)")
    url = MYMEMORY_URL + "?" + urllib.parse.urlencode({"q": text, "langpair": f"Autodetect|{target}"})
    request = urllib.request.Request(url, headers={"User-Agent": "toggle-keys-notifier"})
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception as e:
        raise TranslatorError(f"{MYMEMORY}: {e}") from None
    status = str(data.get("responseStatus"))
    result = (data.get("responseData") or {}).get("translatedText") or ""
    if status == "403" and "DISTINCT LANGUAGES" in result.upper():
        raise _SameLanguage()
    if data.get("quotaFinished"):
        raise TranslatorError(f"{MYMEMORY}: the free daily limit is used up")
    if status != "200" or not result:
        raise TranslatorError(f"{MYMEMORY}: {result or 'no translation'}")
    return result


def _translate_with(service, text, target, alternative):
    if service == GOOGLE:
        result = _google(text, target)
        if alternative and alternative != target and _normalise(result) == _normalise(text):
            return _google(text, alternative), alternative
        return result, target
    try:
        return _mymemory(text, target), target
    except _SameLanguage:
        if not alternative or alternative == target:
            return text, target
        return _mymemory(text, alternative), alternative


def google_refused():
    """True if Google refused a request within the last GOOGLE_RETRY_SECONDS (state.json)."""
    refused_at = app_config.load_state().get("google_refused_at")
    return isinstance(refused_at, (int, float)) and 0 <= time.time() - refused_at < GOOGLE_RETRY_SECONDS


def current_limit():
    """(limit, unit) of the service that will translate: Google 5000 characters, or MyMemory
    500 bytes while Google is refusing requests."""
    return (MYMEMORY_MAX_BYTES, "bytes") if google_refused() else (MAX_CHARS, "characters")


def measure(text, unit):
    return len(text.encode("utf-8")) if unit == "bytes" else len(text)


def translate(text, target="en", alternative="tr"):
    """(translation, language it was translated to, service used).

    If the text is already in `target`, it is translated to `alternative` instead.
    Google Translate is tried first, MyMemory when Google refuses. While Google keeps refusing
    (it was refused within the last hour), MyMemory is tried first. Raises TranslatorError.
    """
    if len(text) > MAX_CHARS:
        raise TranslatorError(f"The text is too long ({len(text)} characters; at most {MAX_CHARS}).")
    errors = []
    order = (MYMEMORY, GOOGLE) if google_refused() else (GOOGLE, MYMEMORY)
    for service in order:
        try:
            result = _translate_with(service, text, target, alternative) + (service,)
        except TranslatorError as e:
            errors.append(str(e))
            if service == GOOGLE and "deep-translator package is missing" not in str(e):
                app_config.update_state(google_refused_at=time.time())
            continue
        if service == GOOGLE and google_refused():
            app_config.update_state(google_refused_at=None)  # Google works again
        return result
    raise TranslatorError("Could not translate. " + "; ".join(errors))

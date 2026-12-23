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

With the "Offline" setting (translation_engine), offline_translator.py translates on this
computer instead and nothing is sent; there is no fallback to the online services.
"""
import json
import os
import platform
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

import app_config

# Google Translate refuses longer texts in one request.
MAX_CHARS = 5000
# MyMemory accepts at most 500 bytes per request.
MYMEMORY_MAX_BYTES = 500
MYMEMORY_URL = "https://api.mymemory.translated.net/get"
MYMEMORY_LIMITS_URL = "https://mymemory.translated.net/doc/usagelimits.php"
# Free characters a day: anonymous, and with an email address (the "de" parameter; no account
# needed). MyMemory does not report what is left, so the app counts what it sends (state.json).
MYMEMORY_DAILY_LIMIT = 5000
MYMEMORY_DAILY_LIMIT_EMAIL = 50000
DAY = 24 * 3600
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
HTTP_TIMEOUT = 15
TOOL_TIMEOUT = 3
GOOGLE = "Google Translate"
MYMEMORY = "MyMemory"
# When Google refuses a request, go straight to MyMemory for this long, then try Google again.
GOOGLE_RETRY_SECONDS = 3600
TURNED_OFF = "Translation is turned off. Turn it on in the menu: Settings → Translate selection."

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


def mymemory_email(settings=None):
    """The email address for MyMemory's higher limit (settings), or "" if none is set."""
    email = (settings or app_config.load_settings()).get("mymemory_email", "").strip()
    return email if EMAIL_PATTERN.match(email) else ""


def mymemory_daily_limit(settings=None):
    return MYMEMORY_DAILY_LIMIT_EMAIL if mymemory_email(settings) else MYMEMORY_DAILY_LIMIT


def _mymemory_log(state=None):
    """[[time, characters], ...] sent to MyMemory in the last 24 hours."""
    now = time.time()
    log = (state or app_config.load_state()).get("mymemory_usage")
    if not isinstance(log, list):
        return []
    return [entry for entry in log if isinstance(entry, list) and len(entry) == 2
            and all(isinstance(v, (int, float)) for v in entry) and 0 <= now - entry[0] < DAY]


def _record_mymemory_use(characters):
    app_config.update_state(mymemory_usage=_mymemory_log() + [[time.time(), characters]])


def mymemory_remaining(settings=None):
    """(characters left, daily limit, time it is available again or None).

    An estimate: MyMemory does not report usage, so this counts what this computer sent in the
    last 24 hours. When MyMemory says the limit is used up, it is 0 until the time it gives."""
    state = app_config.load_state()
    limit = mymemory_daily_limit(settings)
    blocked_until = state.get("mymemory_blocked_until")
    if isinstance(blocked_until, (int, float)) and blocked_until > time.time():
        return 0, limit, blocked_until
    log = _mymemory_log(state)
    left = max(0, limit - sum(characters for _t, characters in log))
    # Without MyMemory's word, "used up" frees up when the oldest counted request is 24 h old.
    again = (min(t for t, _c in log) + DAY) if left == 0 and log else None
    return left, limit, again


def _duration(seconds):
    minutes = max(1, round(seconds / 60))
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def mymemory_status(settings=None):
    """Short text for the menu and the translation box, e.g. "about 4,210 of 5,000 characters
    left today"."""
    left, limit, again = mymemory_remaining(settings)
    if left == 0 and again:
        return f"Daily limit used up, available again in {_duration(again - time.time())}"
    return f"about {left:,} of {limit:,} characters left today"


def service_note(service):
    """Footer of the translation box: the service, with MyMemory's estimate of what is left."""
    return f"{service} ({mymemory_status()})" if service == MYMEMORY else service


def _quota_used_up(message):
    """MyMemory's "YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY. NEXT AVAILABLE IN
    23 HOURS 59 MINUTES 10 SECONDS ..." -> the time it is available again (or in 24 h)."""
    match = re.search(r"(\d+)\s*HOURS?\s*(\d+)\s*MINUTES?\s*(\d+)\s*SECONDS?", message.upper())
    wait = int(match[1]) * 3600 + int(match[2]) * 60 + int(match[3]) if match else DAY
    again = time.time() + wait
    app_config.update_state(mymemory_blocked_until=again)
    return TranslatorError(f"{MYMEMORY}: the free daily limit is used up, "
                           f"available again in {_duration(wait)}"
                           + ("" if mymemory_email() else
                              ". Add your email in the menu (Translate) for 10 times more"))


def _mymemory(text, target):
    """Translation from MyMemory (detects the source language). Raises _SameLanguage."""
    if len(text.encode("utf-8")) > MYMEMORY_MAX_BYTES:
        raise TranslatorError(f"{MYMEMORY}: the text is too long (at most {MYMEMORY_MAX_BYTES} bytes)")
    params = {"q": text, "langpair": f"Autodetect|{target}"}
    email = mymemory_email()
    if email:
        params["de"] = email
    url = MYMEMORY_URL + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": "toggle-keys-notifier"})
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            body = response.read()
    except urllib.error.HTTPError as e:
        # The daily limit comes as HTTP 429 with the explanation in the JSON body.
        body = e.read()
        if not body:
            raise TranslatorError(f"{MYMEMORY}: {e}") from None
    except Exception as e:
        raise TranslatorError(f"{MYMEMORY}: {e}") from None
    try:
        data = json.loads(body.decode("utf-8"))
    except ValueError:
        raise TranslatorError(f"{MYMEMORY}: unexpected answer") from None
    status = str(data.get("responseStatus"))
    result = (data.get("responseData") or {}).get("translatedText") or ""
    if data.get("quotaFinished") or "USED ALL AVAILABLE FREE TRANSLATIONS" in result.upper():
        raise _quota_used_up(result)
    app_config.update_state(mymemory_blocked_until=None)
    _record_mymemory_use(len(text))
    if status == "403" and "DISTINCT LANGUAGES" in result.upper():
        raise _SameLanguage()
    if status != "200" or not result:
        raise TranslatorError(f"{MYMEMORY}: {result or data.get('responseDetails') or 'no translation'}")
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


def offline():
    return app_config.load_settings()["translation_engine"] == "offline"


def current_limit():
    """(limit, unit) of the service that will translate: Google 5000 characters, or MyMemory
    500 bytes while Google is refusing requests (offline: 5000 characters)."""
    if offline():
        return MAX_CHARS, "characters"
    return (MYMEMORY_MAX_BYTES, "bytes") if google_refused() else (MAX_CHARS, "characters")


def measure(text, unit):
    return len(text.encode("utf-8")) if unit == "bytes" else len(text)


def translate(text, target="en", alternative="tr"):
    """(translation, language it was translated to, service used).

    If the text is already in `target`, it is translated to `alternative` instead.
    Google Translate is tried first, MyMemory when Google refuses. While Google keeps refusing
    (it was refused within the last hour), MyMemory is tried first. Offline: only on this
    computer (offline_translator). Raises TranslatorError.
    """
    settings = app_config.load_settings()
    if not settings["translation_enabled"]:
        raise TranslatorError(TURNED_OFF)
    if len(text) > MAX_CHARS:
        raise TranslatorError(f"The text is too long ({len(text)} characters; at most {MAX_CHARS}).")
    if settings["translation_engine"] == "offline":
        import offline_translator
        try:
            return offline_translator.translate(text, target, alternative)
        except offline_translator.OfflineError as e:
            raise TranslatorError(str(e)) from None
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

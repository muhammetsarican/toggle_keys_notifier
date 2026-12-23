"""Offline translation: OPUS-MT models that run on this computer with CTranslate2.

While translating, nothing is sent anywhere. What it needs is downloaded once, from the menu
(Settings > Translate selection > Offline), into the app's data folder (data_dir()):
- the engine: the Python packages ctranslate2, sentencepiece, numpy and py3langid (language
  detection) as wheels from PyPI for this Python version, checked against PyPI's SHA-256;
- one model per direction (offline_models.json), from the GitHub release named there, checked
  against the release's manifest. tools/build_offline_models.py makes those files.

The language of the text is detected; it is translated to the target language, or to the
second language when it is already in the target. Between two languages other than English
the text goes through English. When something is missing there is no fallback to the online
translators: an error says what to download.
"""
import hashlib
import json
import os
import platform
import re
import shutil
import sys
import sysconfig
import tarfile
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile

import app_config

OFFLINE = "Offline (OPUS-MT)"
CATALOG_FILE = os.path.join(app_config.APP_DIR, "offline_models.json")
PYPI_URL = "https://pypi.org/pypi/{}/json"
# Engine packages: (name, versions known to work together).
ENGINE_PACKAGES = (
    ("ctranslate2", ">=4.5,<5"),
    ("sentencepiece", ">=0.2,<0.3"),
    ("numpy", ">=2,<3"),
    ("py3langid", ">=0.3,<0.5"),
)
HTTP_TIMEOUT = 30
# The engine's wheels take about this many times their size once unpacked.
ENGINE_UNPACKED_RATIO = 3.2
CHUNK = 1 << 16
BEAM_SIZE = 4
# A detected language other than the two chosen ones is used only when this sure; otherwise the
# more likely of the two is used (short texts such as "ok" are hard to tell apart).
DETECTION_CONFIDENCE = 0.9
# Joined without spaces when translated into these languages.
NO_SPACES = ("ja", "zh-CN")
# langid's codes for the app's language codes (translator.LANGUAGES).
LANGID_CODES = {"zh-CN": "zh"}
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+(?=\S)|(?<=[。！？])")

_lock = threading.Lock()
_catalog = None
_manifest = None
_wheels = None
_identifier = None
_translators = {}


class OfflineError(Exception):
    """A problem to show to the user."""


class Cancelled(Exception):
    """The download was cancelled."""


# --------------------------------------------------------------------------- #
# Catalog, folders, what is downloaded
# --------------------------------------------------------------------------- #
def catalog():
    global _catalog
    if _catalog is None:
        with open(CATALOG_FILE, encoding="utf-8") as f:
            _catalog = json.load(f)
    return _catalog


def data_dir():
    """Where the engine and the models are stored (they are large, so not in the config folder)."""
    if platform.system() == "Windows":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(app_config._user_home(), "AppData", "Local")
    else:
        base = os.path.join(app_config._user_home(), ".local", "share")
    return os.path.join(base, "toggle_keys_notifier", "offline")


def _engine_tag():
    """The engine is built for one Python version and platform (e.g. cpython-314-linux-x86_64)."""
    return f"{sys.implementation.cache_tag}-{sysconfig.get_platform()}".replace("/", "-")


def engine_dir():
    return os.path.join(data_dir(), "engine", _engine_tag())


def models_dir():
    return os.path.join(data_dir(), "models")


def engine_ready():
    return os.path.isfile(os.path.join(engine_dir(), "engine.json"))


def model_ready(name):
    return os.path.isfile(os.path.join(models_dir(), name, "model.bin"))


def downloaded_size():
    """Bytes used by the offline files."""
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, files in os.walk(data_dir()) for f in files)


def delete_all():
    """Remove the engine and all models."""
    global _identifier
    with _lock:
        _translators.clear()
        _identifier = None
        shutil.rmtree(data_dir(), ignore_errors=True)


def languages():
    """App language codes that can be translated offline (to and from English)."""
    directions = catalog()["directions"]
    codes = {key.split(">")[0] for key in directions}
    return {"en"} | {c for c in codes if c != "en" and f"en>{c}" in directions and f"{c}>en" in directions}


def route(source, target):
    """Directions ("de>en", ...) that translate `source` into `target`, through English if
    needed; [] if they are the same, None if not possible offline."""
    if source == target:
        return []
    directions = catalog()["directions"]
    if f"{source}>{target}" in directions:
        return [f"{source}>{target}"]
    if "en" not in (source, target) and f"{source}>en" in directions and f"en>{target}" in directions:
        return [f"{source}>en", f"en>{target}"]
    return None


def needed_models(target, alternative):
    """Model names for translating between the two chosen languages, both ways; None if one of
    them is not available offline."""
    names = set()
    for source, destination in ((target, alternative), (alternative, target)):
        steps = route(source, destination)
        if steps is None:
            return None
        names.update(catalog()["directions"][step]["model"] for step in steps)
    return sorted(names)


def model_label(name):
    """"Turkish → English" for a model name (a model can serve several directions)."""
    return ", ".join(f"{language_name(a)} → {language_name(b)}"
                     for a, b in (key.split(">") for key, d in catalog()["directions"].items() if d["model"] == name)) \
        or name


def missing_models(target, alternative):
    return [name for name in needed_models(target, alternative) or [] if not model_ready(name)]


def ready(target, alternative):
    """True if the engine and the models for the two chosen languages are downloaded."""
    return needed_models(target, alternative) is not None and engine_ready() \
        and not missing_models(target, alternative)


# --------------------------------------------------------------------------- #
# Downloading
# --------------------------------------------------------------------------- #
def _request(url):
    return urllib.request.Request(url, headers={"User-Agent": f"toggle-keys-notifier/{app_config.get_version()}"})


def _get_json(url, what):
    try:
        with urllib.request.urlopen(_request(url), timeout=HTTP_TIMEOUT) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise OfflineError(f"{what} was not found ({url}).") from None
        raise OfflineError(f"Could not download {what}: HTTP {e.code}.") from None
    except (OSError, ValueError) as e:
        raise OfflineError(f"Could not download {what}: {e}") from None


def models_url():
    """Folder (release) the model files are downloaded from. TKN_OFFLINE_MODELS_URL replaces it,
    e.g. to test files built with tools/build_offline_models.py."""
    override = os.environ.get("TKN_OFFLINE_MODELS_URL")
    if override:
        return override.rstrip("/")
    return f"{app_config.REPO_URL}/releases/download/{catalog()['release']}"


def manifest():
    """The release's list of model files (name -> file, size, sha256, ...)."""
    global _manifest
    if _manifest is None:
        data = _get_json(f"{models_url()}/{catalog()['manifest']}", "The list of offline models")
        if data.get("format") != 1 or not isinstance(data.get("models"), dict):
            raise OfflineError("The list of offline models has a format this version does not know. "
                               "Update the app.")
        _manifest = data["models"]
    return _manifest


def _engine_wheels():
    """(name, version, url, sha256, size) of the engine wheels that suit this Python."""
    global _wheels
    if _wheels is not None:
        return _wheels
    from packaging.specifiers import SpecifierSet
    from packaging.tags import sys_tags
    from packaging.utils import parse_wheel_filename
    from packaging.version import InvalidVersion, Version

    preference = {tag: i for i, tag in enumerate(sys_tags())}
    wheels = []
    for name, versions in ENGINE_PACKAGES:
        data = _get_json(PYPI_URL.format(name), f"The {name} package")
        candidates = []
        for version, files in data.get("releases", {}).items():
            try:
                parsed = Version(version)
            except InvalidVersion:
                continue
            if parsed.is_prerelease or parsed not in SpecifierSet(versions):
                continue
            for file in files:
                if file.get("yanked") or not file["filename"].endswith(".whl"):
                    continue
                try:
                    tags = parse_wheel_filename(file["filename"])[3]
                except ValueError:
                    continue
                rank = min((preference[t] for t in tags if t in preference), default=None)
                if rank is not None:
                    candidates.append((parsed, -rank, file))
        if not candidates:
            raise OfflineError(f"The offline engine is not available for this computer (no {name} for "
                               f"Python {platform.python_version()} on {sysconfig.get_platform()}).")
        version, _, file = max(candidates, key=lambda c: (c[0], c[1]))
        wheels.append((name, str(version), file["url"], file["digests"]["sha256"], file["size"]))
    _wheels = wheels
    return wheels


def download_plan(target, alternative):
    """[(label, download size, size on disk)] still to download for the two languages, in bytes.
    Needs the network."""
    names = needed_models(target, alternative)
    if names is None:
        raise OfflineError(unavailable_message(target, alternative))
    plan = []
    if not engine_ready():
        size = sum(w[4] for w in _engine_wheels())
        plan.append(("Translation engine", size, int(size * ENGINE_UNPACKED_RATIO)))
    files = manifest()
    for name in names:
        if not model_ready(name):
            if name not in files:
                raise OfflineError(f"The model {name} is missing from the offline models release.")
            plan.append((name, files[name]["size"], files[name].get("unpacked_size", files[name]["size"])))
    return plan


def _megabytes(size):
    return f"{size / 1e6:,.0f} MB"


def _check_free_space(plan):
    """Room for everything unpacked, plus the largest download while it is being unpacked."""
    needed = sum(unpacked for _, _, unpacked in plan) + max((size for _, size, _ in plan), default=0)
    folder = data_dir()
    while not os.path.isdir(folder) and os.path.dirname(folder) != folder:
        folder = os.path.dirname(folder)
    free = shutil.disk_usage(folder).free
    if free < needed:
        raise OfflineError(f"Not enough free disk space: about {_megabytes(needed)} is needed, "
                           f"{_megabytes(free)} is free.")


def _fetch(url, path, sha256, size, progress, cancel):
    """Download `url` to `path`, reporting each block to progress(bytes); check its SHA-256."""
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(_request(url), timeout=HTTP_TIMEOUT) as response, open(path, "wb") as f:
            while True:
                if cancel.is_set():
                    raise Cancelled()
                block = response.read(CHUNK)
                if not block:
                    break
                f.write(block)
                digest.update(block)
                progress(len(block))
    except urllib.error.HTTPError as e:
        raise OfflineError(f"Download failed: HTTP {e.code} ({url}).") from None
    except OSError as e:
        raise OfflineError(f"Download failed: {e}") from None
    if digest.hexdigest() != sha256 or os.path.getsize(path) != size:
        raise OfflineError(f"The downloaded file does not match its checksum ({os.path.basename(url)}). "
                           "Try again.")


def _unpack_wheel(wheel, destination):
    """Unpack a wheel (a zip file) the way pip would, for import from `destination`."""
    root = os.path.realpath(destination)
    with zipfile.ZipFile(wheel) as archive:
        for member in archive.infolist():
            name = member.filename
            parts = name.split("/")
            # name-version.data/purelib|platlib/... belongs at the top; scripts, headers... are not needed.
            if parts[0].endswith(".data"):
                if len(parts) < 3 or parts[1] not in ("purelib", "platlib"):
                    continue
                name = "/".join(parts[2:])
            target = os.path.realpath(os.path.join(root, name))
            if not target.startswith(root + os.sep):
                raise OfflineError("Unsafe path in a downloaded package.")
            if member.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with archive.open(member) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)


def _install_engine(work, progress, cancel):
    site = os.path.join(work, "engine")
    os.makedirs(site)
    installed = {}
    for name, version, url, sha256, size in _engine_wheels():
        wheel = os.path.join(work, url.rsplit("/", 1)[-1])
        _fetch(url, wheel, sha256, size, progress, cancel)
        _unpack_wheel(wheel, site)
        os.remove(wheel)
        installed[name] = version
    with open(os.path.join(site, "engine.json"), "w", encoding="utf-8") as f:
        json.dump({"packages": installed, "python": platform.python_version(), "tag": _engine_tag()}, f, indent=2)
    engines = os.path.join(data_dir(), "engine")
    shutil.rmtree(engines, ignore_errors=True)  # also engines for an older Python
    os.makedirs(engines, exist_ok=True)
    os.replace(site, engine_dir())


def _install_model(name, work, progress, cancel):
    entry = manifest()[name]
    archive = os.path.join(work, entry["file"])
    _fetch(f"{models_url()}/{entry['file']}", archive, entry["sha256"], entry["size"], progress, cancel)
    unpacked = os.path.join(work, name)
    with tarfile.open(archive) as tar:
        if hasattr(tarfile, "data_filter"):  # Python 3.11.4+: refuses unsafe members itself
            tar.extractall(unpacked, filter="data")
        else:
            members = tar.getmembers()
            if any(not m.isfile() or os.path.isabs(m.name) or ".." in m.name.split("/") for m in members):
                raise OfflineError(f"Unsafe file in the model {name}.")
            tar.extractall(unpacked, members=members)
    os.remove(archive)
    if not os.path.isfile(os.path.join(unpacked, "model.bin")):
        raise OfflineError(f"The model {name} is incomplete.")
    destination = os.path.join(models_dir(), name)
    shutil.rmtree(destination, ignore_errors=True)
    os.makedirs(models_dir(), exist_ok=True)
    os.replace(unpacked, destination)


def download(target, alternative, progress, cancel):
    """Download what is missing for the two languages. progress(done, total, label) is called
    from this (worker) thread; `cancel` is a threading.Event. Raises OfflineError or Cancelled."""
    plan = download_plan(target, alternative)
    _check_free_space(plan)
    total = sum(size for _, size, _ in plan)
    done = 0
    try:
        os.makedirs(data_dir(), exist_ok=True)
        for leftover in os.listdir(data_dir()):
            if leftover.startswith(".download-"):
                shutil.rmtree(os.path.join(data_dir(), leftover), ignore_errors=True)
        work = tempfile.mkdtemp(prefix=".download-", dir=data_dir())
    except OSError as e:
        raise OfflineError(f"Could not write to {data_dir()}: {e.strerror or e}") from None
    try:
        for label, _, _ in plan:
            def step(size, label=label):
                nonlocal done
                done += size
                progress(done, total, label)
            progress(done, total, label)
            try:
                if label == "Translation engine":
                    _install_engine(work, step, cancel)
                else:
                    _install_model(label, work, step, cancel)
            except (OSError, tarfile.TarError, zipfile.BadZipFile) as e:  # disk full, damaged archive...
                raise OfflineError(f"Could not install {label}: {getattr(e, 'strerror', None) or e}") from None
    finally:
        shutil.rmtree(work, ignore_errors=True)


# --------------------------------------------------------------------------- #
# Translating
# --------------------------------------------------------------------------- #
def language_name(code):
    import translator
    return translator.LANGUAGES.get(code, code)


def unavailable_message(target, alternative):
    missing = [language_name(c) for c in (target, alternative) if c not in languages()]
    return f"{' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} not available offline. " \
           "Choose other languages, or switch to Online."


def _not_downloaded(target, alternative):
    return f"Offline translation for {language_name(target)} and {language_name(alternative)} is not " \
           "downloaded yet. Download it in the menu: Settings → Translate selection → Offline."


def _engine():
    """Import the downloaded engine packages."""
    path = engine_dir()
    if path not in sys.path:
        sys.path.insert(0, path)
    try:
        import ctranslate2
        import sentencepiece
        from py3langid.langid import MODEL_FILE, LanguageIdentifier
    except Exception as e:  # noqa: BLE001 - a broken download, a missing system library...
        raise OfflineError(f"The offline engine could not be loaded ({type(e).__name__}: {e}). Delete the "
                           "offline files in the menu and download them again.") from None
    return ctranslate2, sentencepiece, LanguageIdentifier, MODEL_FILE


def detect(text, target, alternative):
    """App code of the text's language: the more likely of the two chosen languages, unless
    another language is very likely."""
    global _identifier
    _, _, LanguageIdentifier, MODEL_FILE = _engine()
    import translator
    if _identifier is None:
        _identifier = LanguageIdentifier.from_model_file(MODEL_FILE, norm_probs=True)
        _identifier.set_languages([LANGID_CODES.get(c, c) for c in translator.LANGUAGES])
    to_app = {LANGID_CODES.get(c, c): c for c in translator.LANGUAGES}
    ranking = [(to_app[code], probability) for code, probability in _identifier.rank(text) if code in to_app]
    best, probability = ranking[0]
    if best in (target, alternative) or probability >= DETECTION_CONFIDENCE:
        return best
    scores = dict(ranking)
    return max((target, alternative), key=lambda c: scores.get(c, 0.0))


def _model(name):
    ctranslate2, sentencepiece, _, _ = _engine()
    if name not in _translators:
        folder = os.path.join(models_dir(), name)
        try:
            with open(os.path.join(folder, "config.json"), encoding="utf-8") as f:
                # Converted from Hugging Face, the model expects the "</s>" the tokenizer adds; converted
                # from Marian, CTranslate2 adds it itself.
                eos = [] if json.load(f).get("add_source_eos") else ["</s>"]
            _translators[name] = (
                ctranslate2.Translator(folder, device="cpu", compute_type="int8",
                                       intra_threads=min(4, os.cpu_count() or 1)),
                sentencepiece.SentencePieceProcessor(model_file=os.path.join(folder, "source.spm")),
                sentencepiece.SentencePieceProcessor(model_file=os.path.join(folder, "target.spm")),
                eos,
            )
        except Exception as e:  # noqa: BLE001 - a damaged model folder
            raise OfflineError(f"The offline model {name} could not be loaded ({e}). Delete the offline "
                               "files in the menu and download them again.") from None
    return _translators[name]


def _translate_sentences(sentences, direction):
    entry = catalog()["directions"][direction]
    translator, source, target, eos = _model(entry["model"])
    prefix = [entry["prefix"]] if entry.get("prefix") else []
    batch = [prefix + source.encode(s, out_type=str) + eos for s in sentences]
    results = translator.translate_batch(batch, beam_size=BEAM_SIZE, max_batch_size=16)
    return [target.decode([t for t in r.hypotheses[0] if t != "<unk>"]) for r in results]


def _split(text):
    """Lines of sentences (the models translate one sentence at a time best)."""
    return [[p.strip() for p in SENTENCE_END.split(line.strip()) if p.strip()] for line in text.split("\n")]


def translate(text, target, alternative):
    """(translation, language it was translated to, OFFLINE). Raises OfflineError."""
    names = needed_models(target, alternative)
    if names is None:
        raise OfflineError(unavailable_message(target, alternative))
    if not engine_ready() or missing_models(target, alternative):
        raise OfflineError(_not_downloaded(target, alternative))
    with _lock:
        source = detect(text, target, alternative)
        destination = alternative if source == target else target
        steps = route(source, destination)
        if source not in languages():
            raise OfflineError(f"This text looks {language_name(source)}, which is not available offline. "
                               "Switch to Online to translate it.")
        if steps is None or any(not model_ready(catalog()["directions"][s]["model"]) for s in steps):
            raise OfflineError(f"This text looks {language_name(source)}, and offline translation from "
                               f"{language_name(source)} is not downloaded. Choose {language_name(source)} as "
                               "one of the languages in the menu and download it, or switch to Online.")
        lines = _split(text)
        sentences = [s for line in lines for s in line]
        for step in steps:
            if sentences:
                sentences = _translate_sentences(sentences, step)
        joiner = "" if destination in NO_SPACES else " "
        result, position = [], 0
        for line in lines:
            result.append(joiner.join(sentences[position:position + len(line)]))
            position += len(line)
        return "\n".join(result).strip(), destination, OFFLINE

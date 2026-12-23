# Third-party notices

Toggle Keys Notifier is licensed under the [MIT License](LICENSE). It includes or uses
the following third-party works, which keep their own licenses.

## Included in this repository

### Noto Color Emoji: `icons/final/thumbs.png`

The 👍🫰 image shown in the "Updated!" popup is a rendering of two glyphs from the
**Noto Color Emoji** font.

- Source: <https://github.com/googlefonts/noto-emoji>
- Copyright 2013 Google LLC
- License: [SIL Open Font License, Version 1.1](https://openfontlicense.org)

The font itself is not included, only an image made with it.

### Noto Sans and Noto Sans CJK: `icons/final/translate.png`

The "文A" icon of the Translate button is drawn with letters from the **Noto Sans** (A) and
**Noto Sans CJK** (文) fonts.

- Source: <https://github.com/notofonts/latin-greek-cyrillic>, <https://github.com/notofonts/noto-cjk>
- Copyright 2022 The Noto Project Authors; © 2014-2021 Adobe (Noto Sans CJK)
- License: [SIL Open Font License, Version 1.1](https://openfontlicense.org)

The fonts themselves are not included, only an image made with them.

## Installed by `install.sh` (not included in this repository)

`install.sh` downloads these Python packages from PyPI into the app's virtual environment
(see [`requirements.txt`](requirements.txt)):

| Package | License | Project |
| --- | --- | --- |
| CustomTkinter | MIT | <https://github.com/TomSchimansky/CustomTkinter> |
| Pillow | MIT-CMU | <https://python-pillow.org> |
| screeninfo | MIT | <https://github.com/rr-/screeninfo> |
| darkdetect (used by CustomTkinter) | BSD-3-Clause | <https://github.com/albertosottile/darkdetect> |
| packaging (used by CustomTkinter) | Apache-2.0 OR BSD-2-Clause | <https://github.com/pypa/packaging> |
| pystray (tray icon) | LGPL-3.0 | <https://github.com/moses-palmer/pystray> |
| six (used by pystray) | MIT | <https://github.com/benjaminp/six> |
| python-xlib (used by pystray, Linux only) | LGPL-2.1-or-later | <https://github.com/python-xlib/python-xlib> |
| deep-translator (Translate selection) | MIT | <https://github.com/nidhaloff/deep-translator> |
| requests (used by deep-translator) | Apache-2.0 | <https://github.com/psf/requests> |
| urllib3, charset-normalizer (used by requests) | MIT | <https://github.com/urllib3/urllib3>, <https://github.com/jawah/charset_normalizer> |
| idna (used by requests) | BSD-3-Clause | <https://github.com/kjd/idna> |
| certifi (used by requests) | MPL-2.0 | <https://github.com/certifi/python-certifi> |
| beautifulsoup4, soupsieve (used by deep-translator) | MIT | <https://www.crummy.com/software/BeautifulSoup/>, <https://github.com/facelessuser/soupsieve> |
| typing-extensions (used by beautifulsoup4) | PSF-2.0 | <https://github.com/python/typing_extensions> |

The app also uses Python, Tk, PyGObject, GTK 3 (for the Translate button and the translation box) and the
AyatanaAppIndicator library (for the tray icon) from your Linux distribution.

### About the LGPL-licensed pystray

pystray is used unmodified as a separate library; Toggle Keys Notifier itself stays under the
MIT License. On Linux it is installed as a normal Python package that you can replace. The
Windows programs bundle it: you can build them yourself with any pystray version (including a
modified one) using [`build_windows.ps1`](build_windows.ps1) and this project's source code.

## Downloaded for offline translation (only when you choose it)

With **Translate selection → Offline**, the menu downloads these into the app's data folder
(`~/.local/share/toggle_keys_notifier/offline`, Windows: `%LOCALAPPDATA%\toggle_keys_notifier\offline`).
Nothing is downloaded unless you click **Download** there.

| Component | License | Project |
| --- | --- | --- |
| CTranslate2 (translation engine, from PyPI) | MIT | <https://github.com/OpenNMT/CTranslate2> |
| SentencePiece (from PyPI) | Apache-2.0 | <https://github.com/google/sentencepiece> |
| NumPy (from PyPI) | BSD-3-Clause (and the licenses of the libraries its wheels bundle, such as OpenBLAS) | <https://numpy.org> |
| py3langid (language detection, from PyPI) | BSD-3-Clause | <https://github.com/adbar/py3langid> |
| OPUS-MT translation models (from this project's `offline-models-*` GitHub release) | CC BY 4.0 or Apache-2.0, per model; see each model's `MODEL_INFO.txt` | <https://github.com/Helsinki-NLP/Opus-MT> |

The OPUS-MT models are by the Language Technology Research Group at the University of Helsinki
(Jörg Tiedemann and Santhosh Thottingal, "OPUS-MT – Building open translation services for the
World", EAMT 2020). This project converted them to CTranslate2 with int8 weights
([`tools/build_offline_models.py`](tools/build_offline_models.py)); they are not otherwise changed.
[`offline_models.json`](offline_models.json) lists which model is used for each language.

## Bundled into the Windows .exe files

The Windows programs, built with [`build_windows.ps1`](build_windows.ps1), contain the
packages listed above plus:

| Component | License | Project |
| --- | --- | --- |
| Python (with the libraries it ships, such as Tcl/Tk and OpenSSL) | Python Software Foundation License; see Python's `LICENSE.txt` | <https://www.python.org> |
| PyInstaller bootloader | GPL-2.0-or-later with the bootloader exception, which allows distributing the built programs under any license | <https://pyinstaller.org> |

The Windows release zip has a `licenses` folder with the license files of all of these.

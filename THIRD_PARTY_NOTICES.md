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

The app also uses Python and Tk from your Linux distribution.

## Bundled into the Windows .exe files

The Windows programs, built with [`build_windows.ps1`](build_windows.ps1), contain the
packages listed above plus:

| Component | License | Project |
| --- | --- | --- |
| Python (with the libraries it ships, such as Tcl/Tk and OpenSSL) | Python Software Foundation License; see Python's `LICENSE.txt` | <https://www.python.org> |
| PyInstaller bootloader | GPL-2.0-or-later with the bootloader exception, which allows distributing the built programs under any license | <https://pyinstaller.org> |

The Windows release zip has a `licenses` folder with the license files of all of these.

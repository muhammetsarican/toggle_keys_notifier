<#
  Builds the Windows version of Toggle Keys Notifier with PyInstaller.
  Run it on Windows from the project folder:

      powershell -ExecutionPolicy Bypass -File build_windows.ps1

  Result (in dist\):
      Toggle Keys Notifier.exe        the notifier (start this; add it to "Start at login" in the menu)
      Toggle Keys Notifier Menu.exe   the menu (Settings / About)
      Toggle Keys Notifier Translate.exe   translates the copied text (give its shortcut a hotkey)
      toggle-keys-notifier-windows-<version>.zip   both programs + license files, ready to publish

  Needs Python 3.9+ from python.org (with "tcl/tk" selected, the default).
  The GitHub Actions workflow .github/workflows/build-windows.yml runs this script too.
#>
param(
    # Python used to create the build environment ("py" is the python.org launcher).
    [string]$Python = "py"
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe $($Arguments -join ' ') failed with exit code $LASTEXITCODE" }
}

$version = (Get-Content VERSION -Raw).Trim()
Write-Host "==> Building Toggle Keys Notifier $version for Windows"

# 1. Clean build environment with the app's dependencies and PyInstaller
$venv = ".build-venv"
if (-not (Test-Path "$venv\Scripts\python.exe")) {
    Invoke-Checked $Python @("-m", "venv", $venv)
}
$py = (Resolve-Path "$venv\Scripts\python.exe").Path
Invoke-Checked $py @("-m", "pip", "install", "--disable-pip-version-check", "--quiet", "--upgrade", "pip")
Invoke-Checked $py @("-m", "pip", "install", "--disable-pip-version-check", "--quiet", "-r", "requirements.txt", "pyinstaller")

# 2. Three programs: the notifier (main.py), the menu (menu.py) and the translator (translate.py)
$common = @(
    "--noconfirm", "--clean", "--onefile", "--noconsole",
    "--icon", "icons\keyboard.ico",
    "--add-data", "icons;icons",
    "--add-data", "sounds;sounds",
    "--add-data", "VERSION;.",
    # Which offline translation model serves which language (offline_translator.py).
    "--add-data", "offline_models.json;.",
    "--collect-data", "customtkinter",
    # Loaded by Pillow behind the scenes to show images in Tk; PyInstaller does not find it itself.
    "--hidden-import", "PIL._tkinter_finder",
    # pystray picks its Windows backend at runtime; PyInstaller does not find it itself.
    "--hidden-import", "pystray._win32",
    # Used to pick the offline translation engine's wheels for this Python (offline_translator.py).
    "--hidden-import", "packaging.tags", "--hidden-import", "packaging.utils",
    "--hidden-import", "packaging.specifiers", "--hidden-import", "packaging.version"
)
# The offline translation engine (ctranslate2, numpy, sentencepiece, py3langid) is downloaded
# later, from the menu, and imported from outside the .exe; PyInstaller cannot see what it
# needs from Python's standard library, so the translator gets these as well.
$offlineEngine = @()
foreach ($module in @("array", "asyncio", "bz2", "concurrent.futures", "contextvars", "csv", "ctypes", "ctypes.util",
                      "ctypes.wintypes", "dataclasses", "decimal", "fractions", "gzip", "inspect", "json", "logging",
                      "lzma", "numbers", "pickle", "secrets", "stringprep", "unicodedata", "zipfile")) {
    $offlineEngine += @("--hidden-import", $module)
}
Invoke-Checked $py (@("-m", "PyInstaller") + $common + @("--name", "Toggle Keys Notifier", "main.py"))
Invoke-Checked $py (@("-m", "PyInstaller") + $common + @("--name", "Toggle Keys Notifier Menu", "menu.py"))
Invoke-Checked $py (@("-m", "PyInstaller") + $common + $offlineEngine + @("--name", "Toggle Keys Notifier Translate", "translate.py"))

# 3. License files of everything bundled into the .exe files (their licenses require this)
$licenses = "dist\licenses"
Remove-Item $licenses -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $licenses | Out-Null
Copy-Item LICENSE "$licenses\toggle-keys-notifier-LICENSE.txt"
Copy-Item THIRD_PARTY_NOTICES.md "$licenses\THIRD_PARTY_NOTICES.md"
$basePrefix = (& $py -c "import sys; print(sys.base_prefix)").Trim()
if (Test-Path "$basePrefix\LICENSE.txt") {
    # Python's license, including the notices for Tcl/Tk, OpenSSL, etc. it ships with
    Copy-Item "$basePrefix\LICENSE.txt" "$licenses\python-LICENSE.txt"
}
$sitePackages = (& $py -c "import sysconfig; print(sysconfig.get_paths()['purelib'])").Trim()
foreach ($package in @("customtkinter", "pillow", "screeninfo", "darkdetect", "packaging", "pystray", "six", "deep_translator", "requests", "urllib3", "idna", "charset_normalizer", "certifi", "beautifulsoup4", "soupsieve", "typing_extensions", "pyinstaller")) {
    $distInfo = Get-ChildItem $sitePackages -Directory -Filter "*.dist-info" |
        Where-Object { $_.Name -like "$package-*" } | Select-Object -First 1
    if ($null -eq $distInfo) { Write-Warning "No metadata found for $package"; continue }
    $files = Get-ChildItem $distInfo.FullName -Recurse -File |
        Where-Object { $_.Name -match '^(LICEN[CS]E|COPYING|NOTICE)' }
    if (-not $files) { Write-Warning "No license file found for $package"; continue }
    $target = New-Item -ItemType Directory -Force "$licenses\$package"
    $files | Copy-Item -Destination $target.FullName
}

# 4. Zip for publishing
$zip = "dist\toggle-keys-notifier-windows-$version.zip"
Remove-Item $zip -ErrorAction SilentlyContinue
Compress-Archive -DestinationPath $zip -Path @(
    "dist\Toggle Keys Notifier.exe",
    "dist\Toggle Keys Notifier Menu.exe",
    "dist\Toggle Keys Notifier Translate.exe",
    $licenses
)
Write-Host "==> Done: $zip"

"""A double-clickable icon that starts the program, made on this computer (as Spyhop does).

    python -m app --install-shortcut [--if-needed]

The start files run this after setting up, so the icon is made the first time. It opens the start file in a Terminal or
console window, as double-clicking that file does: the program needs that window, and closing it stops the program.

Mac:      <Name>.app in Applications (or ~/Applications if that can't be written to), and a link to it on the Desktop.
Windows:  <Name> shortcuts on the Desktop and in the Start menu.
Linux:    a <Name> entry in the applications menu, and one on the Desktop.

The icon is made here rather than shipped in the zip: Mac and Windows hold back files downloaded from the internet until
they're approved, and one made on the computer isn't marked as downloaded. It points at this folder, so if the folder
moves, double-click the start file in its new place and the icon is made again.
"""
from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, branding

HERE = Path(__file__).resolve().parent          # the app package
ROOT = HERE.parent                               # the folder with the start files
IMG = HERE / "web" / "img"
MAC_START = ROOT / "Start (Mac).command"
WIN_START = ROOT / "Start (Windows).bat"
MARKER = ROOT / ".venv" / "shortcut.txt"         # the folder the icon was made for, and which icon
BUNDLE_ID = f"org.{branding.SLUG}.launcher"


def _q(s) -> str:
    """Quoted for bash."""
    return "'" + str(s).replace("'", "'\\''") + "'"


def _plain(s) -> str:
    """Text safe inside a double-quoted bash and AppleScript string."""
    return "".join(c for c in str(s) if c not in '"$`\\')


def _mac_app_dirs() -> list[Path]:
    return [Path("/Applications"), Path.home() / "Applications"]


def _is_ours(app: Path) -> bool:
    try:
        with open(app / "Contents" / "Info.plist", "rb") as f:
            return plistlib.load(f).get("CFBundleIdentifier") == BUNDLE_ID
    except (OSError, plistlib.InvalidFileException):
        return False


def install_mac(apps_dir: Path | None = None, desktop: Path | None = None) -> list[Path]:
    name = branding.NAME
    if apps_dir is None:
        apps_dir = next((d for d in _mac_app_dirs()[:1] if d.is_dir() and os.access(d, os.W_OK)), Path.home() / "Applications")
        apps_dir.mkdir(exist_ok=True)
        for other in _mac_app_dirs():          # only one: an older one elsewhere goes
            old = other / f"{name}.app"
            if other != apps_dir and old.exists() and _is_ours(old):
                shutil.rmtree(old, ignore_errors=True)
    desktop = desktop if desktop is not None else Path.home() / "Desktop"
    app = apps_dir / f"{name}.app"
    if app.exists():
        shutil.rmtree(app)
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "Resources").mkdir(parents=True)
    shutil.copy2(IMG / "app.icns", app / "Contents" / "Resources" / f"{name}.icns")
    (app / "Contents" / "Resources" / "folder.txt").write_text(str(ROOT), encoding="utf-8")
    with open(app / "Contents" / "Info.plist", "wb") as f:
        plistlib.dump({"CFBundleName": name, "CFBundleDisplayName": name, "CFBundleIdentifier": BUNDLE_ID,
                       "CFBundleVersion": __version__, "CFBundleShortVersionString": __version__, "CFBundlePackageType": "APPL",
                       "CFBundleExecutable": name, "CFBundleIconFile": name, "LSMinimumSystemVersion": "10.13",
                       "NSHighResolutionCapable": True}, f)
    exe = app / "Contents" / "MacOS" / name
    exe.write_text(f"""#!/bin/bash
# Opens "{MAC_START.name}" from {_plain(ROOT)} in Terminal. Made by "python -m app --install-shortcut".
CMD={_q(MAC_START)}
if [ ! -f "$CMD" ]; then
  osascript -e "display alert \\"{_plain(name)} can't find its folder\\" message \\"It was in {_plain(ROOT)}. If you moved the folder, double-click {_plain(MAC_START.stem)} in its new place to update this icon.\\""
  exit 1
fi
open -a Terminal "$CMD"
""", encoding="utf-8")
    exe.chmod(0o755)
    subprocess.run(["touch", str(app)], check=False)          # so the Finder shows the new icon
    made = [app]
    if desktop and desktop.is_dir():
        link = desktop / name
        if link.is_symlink() or link.is_file():
            link.unlink()
        if not link.exists():
            link.symlink_to(app)
            made.append(link)
    return made


def install_windows() -> list[Path]:
    q = lambda p: str(p).replace("'", "''")      # noqa: E731  (quoted for PowerShell)
    ps = f"""
$ErrorActionPreference = 'Stop'
$sh = New-Object -ComObject WScript.Shell
$made = @()
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {{
  if (-not $dir) {{ continue }}
  $path = Join-Path $dir '{q(branding.NAME)}.lnk'
  $s = $sh.CreateShortcut($path)
  $s.TargetPath = '{q(WIN_START)}'
  $s.WorkingDirectory = '{q(ROOT)}'
  $s.IconLocation = '{q(IMG / "app.ico")},0'
  $s.Description = '{q(branding.TAGLINE)}'
  $s.Save()
  $made += $path
}}
$made -join "`n"
"""
    out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "PowerShell couldn't make the shortcut")
    return [Path(p) for p in out.stdout.split("\n") if p.strip()]


def install_linux(apps_dir: Path | None = None, desktop: Path | None = None) -> list[Path]:
    apps_dir = apps_dir or Path.home() / ".local" / "share" / "applications"
    desktop = desktop if desktop is not None else Path.home() / "Desktop"
    apps_dir.mkdir(parents=True, exist_ok=True)
    entry = f"""[Desktop Entry]
Type=Application
Name={branding.NAME}
Comment={branding.TAGLINE}
Exec=bash "{MAC_START}"
Path={ROOT}
Icon={IMG / 'app.png'}
Terminal=true
Categories=Science;Education;
"""
    made = []
    for d in (apps_dir, desktop):
        if d and d.is_dir():
            p = d / f"{branding.SLUG}.desktop"
            p.write_text(entry, encoding="utf-8")
            p.chmod(0o755)
            made.append(p)
    return made


def _made_for() -> str:
    """This folder and the icon files' fingerprint: when either changes (the folder moves, a new icon comes with an
    update), the start file makes the icon again."""
    import hashlib
    h = hashlib.sha256()
    for f in ("app.icns", "app.ico", "app.png"):
        try:
            h.update((IMG / f).read_bytes())
        except OSError:
            pass
    return f"{ROOT}\n{h.hexdigest()[:16]}"


def installed() -> bool:
    """True if the icon has been made for this folder, with these icon files, already."""
    try:
        if MARKER.read_text(encoding="utf-8").strip() != _made_for():
            return False
    except (OSError, ValueError):
        return False
    if sys.platform == "darwin":
        return any((d / f"{branding.NAME}.app").exists() for d in _mac_app_dirs())
    return True


def install() -> list[Path]:
    made = install_mac() if sys.platform == "darwin" else install_windows() if sys.platform.startswith("win") else install_linux()
    try:
        MARKER.parent.mkdir(exist_ok=True)
        MARKER.write_text(_made_for(), encoding="utf-8")
    except OSError:
        pass
    return made


def main(if_needed: bool = False) -> int:
    if if_needed and installed():
        return 0
    try:
        made = install()
    except Exception as e:      # noqa: BLE001  (any failure, said plainly; the program still starts)
        print(f"Couldn't make the {branding.NAME} icon: {e}")
        return 1
    print(f"Made the {branding.NAME} icon:")
    for p in made:
        print(f"  {p}")
    if sys.platform == "darwin":
        print("It's in Applications (and Launchpad) and on your Desktop. Drag it to the Dock to keep it handy.")
        subprocess.run(["open", "-R", str(made[0])], check=False, timeout=10)
    elif sys.platform.startswith("win"):
        print("It's on your Desktop and in the Start menu. Right-click it to pin it to the taskbar.")
    print(f"The icon opens {branding.NAME} in a window like this one: keep that window open while you use it.")
    return 0

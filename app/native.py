"""The computer's own folder and "Save as" dialogs, opened for the page (as Spyhop does).

The server runs on the computer the person is using, so it can show the operating system's dialogs and hand the page the
path chosen, which a browser's own pickers never tell a page. No GUI toolkit is needed:

  Mac      AppleScript (osascript): choose folder, choose file name
  Windows  PowerShell and Windows Forms: FolderBrowserDialog, SaveFileDialog, with an invisible topmost owner window so
           the dialog opens in front of the browser
  Linux    zenity or kdialog, where one is installed

Each returns the path chosen, or None if the person cancelled. Unavailable is raised when no dialog can be shown here;
the page then uses its own folder picker. APP_NATIVE_DIALOGS=0 turns them off (the browser walkthroughs in tests/ui).
"""
from __future__ import annotations

import os
import platform
import subprocess
from pathlib import Path

WAIT_S = 600


class Unavailable(Exception):
    pass


def _as_q(s: str) -> str:
    """A string for inside AppleScript double quotes."""
    return str(s).replace("\\", "\\\\").replace('"', '\\"')


def _ps_q(s: str) -> str:
    """A string for inside PowerShell single quotes."""
    return str(s).replace("'", "''")


# Windows' dialogs are given a topmost owner so they open in front of the browser window
_PS_OWNER = "$o=New-Object System.Windows.Forms.Form -Property @{TopMost=$true;ShowInTaskbar=$false};"


def _start(start: str | None) -> str:
    """A folder to open the dialog in: the one given if it's there, else the nearest one above it, else home."""
    p = Path(str(start)).expanduser() if start else Path.home()
    while not p.is_dir() and p.parent != p:
        p = p.parent
    return str(p if p.is_dir() else Path.home())


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=WAIT_S)


def _off():
    if os.environ.get("APP_NATIVE_DIALOGS") == "0":
        raise Unavailable("The computer's own dialogs are turned off.")


def choose_folder(start: str | None, prompt: str = "Choose a folder") -> str | None:
    _off()
    start, system = _start(start), platform.system()
    try:
        if system == "Darwin":
            script = (f'POSIX path of (choose folder with prompt "{_as_q(prompt)}" '
                      f'default location (POSIX file "{_as_q(start)}"))')
            r = _run(["osascript", "-e", script])
            return (r.stdout.strip().rstrip("/") or None) if r.returncode == 0 else None
        if system == "Windows":
            ps = ("Add-Type -AssemblyName System.Windows.Forms;" + _PS_OWNER +
                  "$f=New-Object System.Windows.Forms.FolderBrowserDialog;"
                  f"$f.Description='{_ps_q(prompt)}';"
                  f"$f.SelectedPath='{_ps_q(start)}';"
                  "$f.ShowNewFolderButton=$true;"
                  "if($f.ShowDialog($o) -eq 'OK'){$f.SelectedPath}")
            r = _run(["powershell", "-NoProfile", "-STA", "-Command", ps])
            return r.stdout.strip() or None
        for cmd in (["zenity", "--file-selection", "--directory", f"--title={prompt}", f"--filename={start}/"],
                    ["kdialog", "--getexistingdirectory", start, "--title", prompt]):
            try:
                r = _run(cmd)
            except FileNotFoundError:
                continue
            return (r.stdout.strip() or None) if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        pass
    raise Unavailable("No folder dialog can be shown on this computer.")


def choose_file(start: str | None, prompt: str = "Choose a file", kinds: tuple = ()) -> str | None:
    """The computer's own "Open" dialog, for one file (of the extensions in `kinds`, without dots). The path, or None."""
    _off()
    start, system = _start(start), platform.system()
    try:
        if system == "Darwin":
            types = f' of type {{{", ".join(chr(34) + k + chr(34) for k in kinds)}}}' if kinds else ""
            script = (f'POSIX path of (choose file with prompt "{_as_q(prompt)}"{types} '
                      f'default location (POSIX file "{_as_q(start)}"))')
            r = _run(["osascript", "-e", script])
            return (r.stdout.strip() or None) if r.returncode == 0 else None
        if system == "Windows":
            flt = ("Files (" + ";".join(f"*.{k}" for k in kinds) + ")|" + ";".join(f"*.{k}" for k in kinds) + "|" if kinds else "") + "All files (*.*)|*.*"
            ps = ("Add-Type -AssemblyName System.Windows.Forms;" + _PS_OWNER +
                  "$f=New-Object System.Windows.Forms.OpenFileDialog;"
                  f"$f.Title='{_ps_q(prompt)}';"
                  f"$f.InitialDirectory='{_ps_q(start)}';"
                  f"$f.Filter='{_ps_q(flt)}';"
                  "if($f.ShowDialog($o) -eq 'OK'){$f.FileName}")
            r = _run(["powershell", "-NoProfile", "-STA", "-Command", ps])
            return r.stdout.strip() or None
        for cmd in (["zenity", "--file-selection", f"--title={prompt}", f"--filename={start}/"],
                    ["kdialog", "--getopenfilename", start, "--title", prompt]):
            try:
                r = _run(cmd)
            except FileNotFoundError:
                continue
            return (r.stdout.strip() or None) if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        pass
    raise Unavailable("No file dialog can be shown on this computer.")


def choose_save(start: str | None, name: str, prompt: str = "Save as") -> str | None:
    """The computer's own "Save as" dialog, suggesting `name` in `start`; it asks before replacing a file. The path, or None."""
    _off()
    start, system = _start(start), platform.system()
    ext = Path(name).suffix.lstrip(".")
    try:
        if system == "Darwin":
            script = (f'POSIX path of (choose file name with prompt "{_as_q(prompt)}" default name "{_as_q(name)}" '
                      f'default location (POSIX file "{_as_q(start)}"))')
            r = _run(["osascript", "-e", script])
            return (r.stdout.strip() or None) if r.returncode == 0 else None
        if system == "Windows":
            flt = f"{ext.upper()} file (*.{ext})|*.{ext}|All files (*.*)|*.*" if ext else "All files (*.*)|*.*"
            ps = ("Add-Type -AssemblyName System.Windows.Forms;" + _PS_OWNER +
                  "$f=New-Object System.Windows.Forms.SaveFileDialog;"
                  f"$f.Title='{_ps_q(prompt)}';"
                  f"$f.InitialDirectory='{_ps_q(start)}';"
                  f"$f.FileName='{_ps_q(name)}';"
                  f"$f.Filter='{_ps_q(flt)}';"
                  "$f.OverwritePrompt=$true;"
                  "if($f.ShowDialog($o) -eq 'OK'){$f.FileName}")
            r = _run(["powershell", "-NoProfile", "-STA", "-Command", ps])
            return r.stdout.strip() or None
        for cmd in (["zenity", "--file-selection", "--save", "--confirm-overwrite", f"--title={prompt}", f"--filename={start}/{name}"],
                    ["kdialog", "--getsavefilename", f"{start}/{name}", "--title", prompt]):
            try:
                r = _run(cmd)
            except FileNotFoundError:
                continue
            return (r.stdout.strip() or None) if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        pass
    raise Unavailable("No Save dialog can be shown on this computer.")

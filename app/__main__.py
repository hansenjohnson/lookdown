"""Command line: python -m app"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import webbrowser
from pathlib import Path

from . import PYTHON_TESTED, __version__, branding, python_supported


def browsers() -> list[Path]:
    if sys.platform.startswith("win"):
        roots = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        return [Path(r) / x for r in roots if r for x in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")]
    if sys.platform == "darwin":
        return [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    return [Path(p) for p in map(shutil.which, ("google-chrome", "chromium", "microsoft-edge")) if p]


def show(url: str):
    for b in browsers():
        if b.exists():
            try:
                subprocess.Popen([str(b), f"--app={url}", "--window-size=1500,950"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            except OSError:
                pass
    webbrowser.open(url)


def running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/alive", timeout=2) as r:
            return json.load(r).get("slug") == branding.SLUG
    except (OSError, ValueError, AttributeError):
        return False


def main():
    ap = argparse.ArgumentParser(prog=branding.SLUG, description=f"{branding.NAME} {__version__}: {branding.TAGLINE}")
    ap.add_argument("project", nargs="?", help="a project folder to open")
    ap.add_argument("--port", type=int, default=branding.PORT)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--version", action="version", version=f"{branding.NAME} {__version__}")
    ap.add_argument("--install-shortcut", action="store_true", help=f"make a double-clickable {branding.NAME} icon (Desktop, and Applications or the Start menu), then stop")
    ap.add_argument("--prepare", metavar="DATA_FOLDER", help="make playback copies of every video in a data folder that needs one, kept with the raw data, then stop")
    ap.add_argument("--if-needed", action="store_true", help="with --install-shortcut: only if it hasn't been made for this folder yet")
    a = ap.parse_args()
    if a.prepare:
        from .prepare import main as prepare
        sys.exit(prepare(a.prepare))
    if a.install_shortcut:
        from .shortcut import main as make_icon
        sys.exit(make_icon(a.if_needed))
    from . import diag, instance
    from .config import setup_logging
    setup_logging(a.verbose)
    diag.setup_crash_log()
    if not python_supported():
        lo, hi = (".".join(map(str, v)) for v in PYTHON_TESTED)
        print(f"Warning: {branding.NAME} is tested with Python {lo} to {hi}, and this is Python {sys.version.split()[0]}. "
              "If it misbehaves, delete the .venv folder beside the start file and open the start file again.")
    url = f"http://127.0.0.1:{a.port}/"
    if not instance.acquire(a.port, wait_s=2):            # one copy per computer: open a window onto the one running
        other = instance.running() or {}
        there = f"http://127.0.0.1:{other.get('port', a.port)}/"
        print(f"{branding.NAME} is already running on this computer ({there}). Opening its window.")
        if not a.no_browser:
            show(there)
        return
    if running(a.port):
        print(f"{branding.NAME} is already running. Opening its window.")
        if not a.no_browser:
            show(url)
        return
    from aiohttp import web

    from .project import Project, ProjectError
    from .server import App
    app = App()
    if a.project:
        try:
            app.project = Project.load(Path(a.project).expanduser().resolve())
        except ProjectError as e:
            sys.exit(str(e))
    else:                                        # the project open last time, if it's still there
        from .config import settings
        last = settings().get("last_project")
        if last:
            try:
                app.project = Project.load(Path(last))
            except ProjectError:
                pass
    diag.log_startup(str(app.project.folder) if app.project else None)
    print(f"{branding.NAME} {__version__} is running at {url}\nKeep this window open while you work. Close it, or press Ctrl+C, to quit.")
    built = app.build()
    if not a.no_browser:
        async def opened(_):
            import asyncio
            asyncio.get_running_loop().call_later(0.5, show, url)
        built.on_startup.append(opened)
    try:
        web.run_app(built, host="127.0.0.1", port=a.port, print=None, access_log=None)
    except OSError as e:
        sys.exit(f"Port {a.port} is in use by another program ({e.strerror}). Try: python -m app --port {a.port + 1}")
    finally:
        instance.release()


if __name__ == "__main__":
    main()

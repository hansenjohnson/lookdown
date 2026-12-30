"""Checking for a newer version (Settings › About › Check for updates).

Releases are published on GitHub (https://github.com/<branding.REPO>/releases), tagged with the version, such as v0.27.1.
The check asks GitHub for the latest release and compares its version with this one. It only asks when the person presses
the button, and never downloads or installs anything: the page says how to update.

APP_UPDATE_API overrides the GitHub API address (the tests use it).
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from . import __version__, branding

REPO_URL = f"https://github.com/{branding.REPO}"
PROGRAM_DIR = Path(__file__).resolve().parent.parent
TIMEOUT = 15


class UpdateError(Exception):
    pass


def api() -> str:
    return os.environ.get("APP_UPDATE_API") or f"https://api.github.com/repos/{branding.REPO}"


def parse_version(v) -> tuple[int, ...] | None:
    m = re.match(r"^\s*v?(\d+)\.(\d+)(?:\.(\d+))?", str(v or ""))
    return tuple(int(x or 0) for x in m.groups()) if m else None


def is_newer(remote, local=__version__) -> bool:
    a, b = parse_version(remote), parse_version(local)
    return bool(a and b and a > b)


def _get(url: str):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": f"{branding.NAME}/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError(f"No release has been published yet ({REPO_URL}/releases).") from e
        if e.code in (403, 429):
            raise UpdateError("GitHub refused the request: it limits how often one network can ask (try again in an hour), "
                              "or a network filter is blocking it.") from e
        raise UpdateError(f"GitHub answered {e.code} {e.reason}.") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise UpdateError("Couldn't reach GitHub. Check the internet connection and try again.") from e
    except ValueError as e:
        raise UpdateError("GitHub's answer couldn't be read.") from e


def check() -> dict:
    """{current, latest, newer, name, published, notes, url, git}: the latest release on GitHub against this version."""
    rel = _get(f"{api()}/releases/latest")
    latest = str(rel.get("tag_name") or "").lstrip("vV")
    if not parse_version(latest):
        raise UpdateError(f"The latest release's tag ({rel.get('tag_name')!r}) isn't a version number.")
    return {"current": __version__, "latest": latest, "newer": is_newer(latest), "name": rel.get("name") or f"v{latest}",
            "published": rel.get("published_at") or "", "notes": rel.get("body") or "",
            "url": rel.get("html_url") or f"{REPO_URL}/releases/latest", "releases": f"{REPO_URL}/releases",
            "git": (PROGRAM_DIR / ".git").exists(), "folder": str(PROGRAM_DIR)}

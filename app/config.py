"""Per-computer folders and settings (never stored in a project)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .branding import NAME, SLUG


def settings_dir() -> Path:
    env = os.environ.get("APP_SETTINGS_DIR")
    if env:
        p = Path(env)
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / NAME
    elif sys.platform.startswith("win"):
        p = Path(os.environ.get("APPDATA", Path.home())) / NAME
    else:
        p = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / SLUG
    p.mkdir(parents=True, exist_ok=True)
    return p


def projects_dir() -> Path:
    """Where projects are kept unless one is opened from elsewhere: each in a folder of its own, named after it."""
    p = settings_dir() / "projects"
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir() -> Path:
    p = settings_dir() / "cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_json(path: Path, data) -> None:
    """Write a JSON file so that a crash or a full disk can't leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def recent() -> list[str]:
    try:
        got = json.loads((settings_dir() / "recent.json").read_text(encoding="utf-8"))
        return [p for p in got if isinstance(p, str)]
    except (OSError, ValueError):
        return []


def add_recent(folder: Path) -> None:
    me = str(folder)
    write_json(settings_dir() / "recent.json", [me] + [p for p in recent() if p != me][:9])


def settings() -> dict:
    """This computer's own choices, such as the annotator's name."""
    try:
        got = json.loads((settings_dir() / "settings.json").read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(changes: dict) -> dict:
    s = {**settings(), **changes}
    write_json(settings_dir() / "settings.json", s)
    return s

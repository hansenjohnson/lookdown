"""Playback copies for a whole data folder, from a terminal: python -m app --prepare <data folder>

The same copies as Project › Current › Make playback copies: every video too big (or the wrong kind) to play in the browser
gets a copy in the playback folder at the top of the data folder (media.SHARED_DIR), checked against its original. Videos
that already have one are skipped, so it can be stopped (Ctrl+C) and run again. DJI's split-screen videos (_S) are left
out, as Find flights leaves them out. Videos with the drone's own small copy beside them (.LRF) don't need one.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path, PurePosixPath

from . import media
from .catalog import Catalog
from .project import VIEW_NAME


def todo(root: Path, files: dict) -> list[str]:
    out = []
    lrf = {str(PurePosixPath(r).with_suffix("")).lower() for r, e in files.items() if e.get("kind") == "lrf"}
    for rel, e in sorted(files.items()):
        if e.get("kind") != "video" or "problem" in e or not media.needs_copy(e["info"]):
            continue
        m = VIEW_NAME.match(PurePosixPath(rel).stem)
        if (m and m.group(2).upper() == "S") or str(PurePosixPath(rel).with_suffix("")).lower() in lrf:
            continue
        if not media.shared_copy(root, rel, root / rel):
            out.append(rel)
    return out


def main(folder: str) -> int:
    root = Path(folder).expanduser().resolve()
    if not root.is_dir():
        print(f"{root} isn't a folder.")
        return 1
    print(f"Looking through {root}…")
    files = Catalog(root, None).refresh("", lambda i, n: None)
    work = todo(root, files)
    if not work:
        print("Every video that needs a playback copy has one.")
        return 0
    print(f"{len(work)} videos need a playback copy, kept in {root / media.SHARED_DIR}.")
    stop, bad = threading.Event(), 0
    for i, rel in enumerate(work, 1):
        t0, last = time.time(), [0.0]

        def say(x):
            if x - last[0] >= 0.05 or x >= 1:
                last[0] = x
                print(f"\r  {i}/{len(work)} {rel}: {round(100 * x)}%", end="", flush=True)
        try:
            media.make_shared(root, rel, say, stop)
            print(f"\r  {i}/{len(work)} {rel}: made in {time.time() - t0:.0f} s")
        except KeyboardInterrupt:
            stop.set()
            print("\nStopped. Run it again to go on.")
            return 1
        except Exception as e:
            bad += 1
            print(f"\r  {i}/{len(work)} {rel}: not made: {e}")
    print("Done." if not bad else f"Done, but {bad} couldn't be made.")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

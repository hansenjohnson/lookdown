"""Reading video with PyAV: what's in a file, single frames from the original, and small playback copies."""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from . import __version__, branding
from .config import cache_dir

log = logging.getLogger("app.media")
VIDEO_TYPES = {".mp4", ".mov", ".m4v"}
PLAYS_IN_BROWSER = {"h264"}
PROXY_WIDTH = 1280


class MediaProblem(Exception):
    pass


def _open(path: Path):
    try:
        return av.open(str(path))
    except FileNotFoundError as e:
        raise MediaProblem(f"{path.name} isn't there. Is the drive connected?") from e
    except (av.FFmpegError, OSError) as e:
        raise MediaProblem(f"{path.name} can't be opened. It may still be copying, or be damaged.") from e


def _stream(c):
    if not c.streams.video:
        raise MediaProblem("There is no video in this file.")
    return c.streams.video[0]


def probe(path: Path) -> dict:
    with _open(path) as c:
        s = _stream(c)
        rate = s.average_rate or s.guessed_rate
        if not rate:
            raise MediaProblem(f"{path.name} has no frame rate.")
        entries = getattr(s, "index_entries", None)
        if entries is not None and len(entries) and entries[-1].pos + entries[-1].size > path.stat().st_size:
            raise MediaProblem(f"{path.name} is cut short. It may still be copying.")
        made = None
        for tags in (c.metadata, s.metadata):
            if tags.get("creation_time"):
                try:
                    made = datetime.fromisoformat(tags["creation_time"].replace("Z", "+00:00"))
                    made = (made if made.tzinfo else made.replace(tzinfo=timezone.utc)).timestamp()
                    break
                except ValueError:
                    pass
        dur = float(s.duration * s.time_base) if s.duration else float((c.duration or 0) / av.time_base)
        tags = {k.lower(): v for k, v in c.metadata.items()}
        return {"codec": s.codec_context.name, "pix_fmt": s.codec_context.pix_fmt, "width": s.codec_context.width, "height": s.codec_context.height,
                "fps": [rate.numerator, rate.denominator], "duration": dur,
                "frames": s.frames or int(round(dur * float(rate))), "created": made,
                "encoder": " ".join(str(tags.get(k, "")) for k in ("encoder", "model", "com.apple.quicktime.model")).strip(),
                "bytes": path.stat().st_size}


class FrameSource:
    """Exact frames from one video. Frame 0 is the first; its media time is 0."""

    def __init__(self, path: Path):
        self.path, self.lock, self.closed = path, threading.Lock(), False
        self.c = _open(path)
        self.s = _stream(self.c)
        self.s.codec_context.thread_type = "AUTO"
        self.tb: Fraction = self.s.time_base
        self.dec, self.at = None, -1            # the running decoder, and the last frame it gave
        self.pts = self._index()
        self.cache: OrderedDict[tuple, bytes] = OrderedDict()

    def _index(self) -> np.ndarray:
        """The time stamp of every frame, in display order."""
        entries = getattr(self.s, "index_entries", None)
        if entries is not None and len(entries) > 1:
            ts = np.array([e.timestamp for e in entries], dtype=np.int64)       # decode times
        else:
            ts = np.array([p.dts for p in self.c.demux(self.s) if p.dts is not None], dtype=np.int64)
        self._seek(0)
        first = next(self.c.decode(self.s), None)
        if first is None or first.pts is None or not len(ts):
            raise MediaProblem(f"No frames could be read from {self.path.name}.")
        ts.sort()
        # With B-frames, decode times run a constant step ahead of display times.
        return ts - ts[0] + first.pts

    def _seek(self, pts: int):
        self.c.seek(int(pts), stream=self.s, backward=True, any_frame=False)

    def __len__(self):
        return len(self.pts)

    def time_of(self, n: int) -> float:
        return float((int(self.pts[n]) - int(self.pts[0])) * self.tb)

    def frame_at(self, media_s: float) -> int:
        """The frame on screen at a media time."""
        t = int(self.pts[0]) + (media_s + 1e-4) / float(self.tb)
        return int(np.clip(np.searchsorted(self.pts, t, side="right") - 1, 0, len(self.pts) - 1))

    def _reopen(self):
        """Open the video again, if the pool closed it (to keep few open) while another request still had it."""
        if self.closed:
            self.c = _open(self.path)
            self.s = _stream(self.c)
            self.s.codec_context.thread_type = "AUTO"
            self.dec, self.at, self.closed = None, -1, False

    def _decode(self, n: int):
        self._reopen()
        want = int(self.pts[n])
        slack = max(1, int(np.median(np.diff(self.pts[:50]))) // 2) if len(self.pts) > 1 else 1
        for attempt in range(2):
            if attempt or self.dec is None or not 0 < n - self.at <= 40:
                self._seek(want)
                self.dec = self.c.decode(self.s)
            for fr in self.dec:
                if fr.pts is not None and fr.pts >= want - slack:
                    self.at = n
                    return fr
            self.dec = None
        raise MediaProblem(f"Frame {n} of {self.path.name} couldn't be read.")

    def rgb(self, n: int) -> np.ndarray:
        """Frame n as an RGB array at full size, for anything that looks at the picture itself (detectors, later)."""
        n = max(0, min(n, len(self.pts) - 1))
        with self.lock:
            return self._decode(n).reformat(format="rgb24").to_ndarray()

    def image(self, n: int, width: int | None = None, fmt: str = "jpeg", quality: int = 90) -> bytes:
        """Frame n as a JPEG (quick, for stepping) or a lossless PNG (for measuring: every pixel as decoded)."""
        n = max(0, min(n, len(self.pts) - 1))
        key = (n, width, fmt, quality)
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
            try:
                fr = self._decode(n)
            except av.FFmpegError as e:
                self.dec = None
                raise MediaProblem(f"Frame {n} of {self.path.name} couldn't be read ({e}).") from e
            w = min(width or fr.width, fr.width)
            h = round(fr.height * w / fr.width)
            hd = {"src_colorspace": "ITU709"} if fr.height >= 720 and "bt" not in str(fr.colorspace).lower() \
                and int(fr.colorspace) in (0, 2) else {}
            img = fr.reformat(width=w, height=h, format="rgb24", **hd).to_image()
            buf = io.BytesIO()
            if fmt == "png":
                img.save(buf, "PNG", compress_level=1)          # lossless; light compression, to be quick
            else:
                img.save(buf, "JPEG", quality=quality, subsampling=0)
            self.cache[key] = out = buf.getvalue()
            # the last few frames, for stepping back and forth: at most 24, and 150 MB (a 4K PNG can be 20 MB)
            while len(self.cache) > 1 and (len(self.cache) > 24 or sum(map(len, self.cache.values())) > 150e6):
                self.cache.popitem(last=False)
            return out

    def close(self):
        with self.lock:
            if not self.closed:
                self.c.close()
                self.closed, self.dec = True, None


class FramePool:
    """Keeps the last few videos open, so that stepping through frames is quick."""

    def __init__(self, size: int = 3):
        self.size, self.open, self.lock = size, OrderedDict(), threading.Lock()

    def get(self, path: Path) -> FrameSource:
        with self.lock:
            st = path.stat() if path.exists() else None
            if st is None:
                raise MediaProblem(f"{path.name} isn't there. Is the drive connected?")
            key = (str(path), st.st_size, st.st_mtime_ns)
            if key not in self.open:
                self.open[key] = FrameSource(path)
                while len(self.open) > self.size:
                    self.open.popitem(last=False)[1].close()
            self.open.move_to_end(key)
            return self.open[key]

    def clear(self):
        with self.lock:
            for f in self.open.values():
                f.close()
            self.open.clear()


# ------------------------------------------------------------------ playback copies
def proxy_path(src: Path) -> Path:
    st = src.stat()
    h = hashlib.sha256(f"{src.name}|{st.st_size}|{int(st.st_mtime)}|{PROXY_WIDTH}".encode()).hexdigest()[:20]
    d = cache_dir() / "playback"
    d.mkdir(exist_ok=True)
    return d / f"{src.stem}_{h}.mp4"


# Playback copies kept with the raw data (Project › Current › Make playback copies, or python -m app prepare): in this folder
# at the data folder's top, mirroring the videos' paths, so every project and computer using the drive finds them.
SHARED_DIR = f"{branding.SLUG}-playback"
SHARED_WIDTH = 1920


def shared_path(root: Path, rel: str) -> Path:
    """Where the shared playback copy of the video at `rel` (in the data folder `root`) goes: its own name, plus .mp4."""
    p = Path(rel)
    return root / SHARED_DIR / p.parent / (p.name + ".mp4")


def shared_copy(root: Path, rel: str, src: Path) -> Path | None:
    """The shared playback copy of a video, if there is one made from this very file (its size and length, written beside
    the copy when it was made and checked)."""
    dest = shared_path(root, rel)
    try:
        info = json.loads(dest.with_suffix(".json").read_text(encoding="utf-8"))
        return dest if dest.is_file() and info.get("source_bytes") == src.stat().st_size else None
    except (OSError, ValueError):
        return None


def needs_copy(info: dict) -> bool:
    """Whether a video (its probe) needs a copy to play in the browser: too big, or a codec or depth it can't play."""
    return not (info["codec"] in PLAYS_IN_BROWSER and info["width"] <= 1920 and "10" not in info["pix_fmt"])


def make_shared(root: Path, rel: str, progress, stop: threading.Event) -> Path:
    """Make the shared playback copy of one video, check that it lines up with the original (its length and frames), and
    write what it was made from beside it. A copy that doesn't line up is not kept."""
    src = root / rel
    dest = shared_path(root, rel)
    dest.parent.mkdir(parents=True, exist_ok=True)
    make_proxy(src, dest, progress, stop, width=SHARED_WIDTH, preset="veryfast")
    a, b = probe(src), probe(dest)
    frame = b["fps"][1] / b["fps"][0]
    if abs(a["duration"] - b["duration"]) > 1.5 * frame or abs(a["frames"] - b["frames"]) > 1:
        dest.unlink(missing_ok=True)
        raise MediaProblem(f"The copy of {src.name} doesn't line up with it ({b['frames']} frames, {b['duration']:.2f} s against "
                           f"{a['frames']} and {a['duration']:.2f} s), so it wasn't kept.")
    side = dest.with_suffix(".json")
    tmp = side.with_suffix(".json.part")
    tmp.write_text(json.dumps({"source": Path(rel).as_posix(), "source_bytes": src.stat().st_size, "frames": a["frames"],
                               "duration": a["duration"], "width": b["width"], "height": b["height"], "app": branding.NAME,
                               "version": __version__}, indent=1), encoding="utf-8")
    os.replace(tmp, side)
    return dest


def color_tags(frame) -> dict:
    """A video's color: range, matrix, primaries and transfer, as the frame says; HD's (BT.709, TV range) where it says
    nothing. Written into playback copies for players that don't assume HD's for a video that says nothing (the browser
    does, so copies made without them show the same)."""
    def v(x, unknown=(0, 2)):
        return None if x is None or int(x) in unknown else int(x)
    return {"range": v(getattr(frame, "color_range", None), (0,)) or 1, "matrix": v(getattr(frame, "colorspace", None)) or 1,
            "primaries": v(getattr(frame, "color_primaries", None)) or 1, "transfer": v(getattr(frame, "color_trc", None)) or 1}


def make_proxy(src: Path, dest: Path, progress, stop: threading.Event, width: int = PROXY_WIDTH, preset: str = "superfast") -> None:
    """A small H.264 copy for playing. Frame times are kept exactly, so it lines up with the original."""
    tmp = dest.with_name(dest.name + ".part")
    try:
        with _open(src) as c, av.open(str(tmp), "w", format="mp4", options={"movflags": "faststart"}) as out:
            s = _stream(c)
            s.codec_context.thread_type = "AUTO"
            s.codec_context.thread_count = max(2, (os.cpu_count() or 4) // 2)       # runs in the background: leave room for stepping
            total = s.frames or 1
            w = min(width, s.codec_context.width)
            h = round(s.codec_context.height * w / s.codec_context.width / 2) * 2
            o = out.add_stream("libx264", rate=s.average_rate)
            o.time_base = s.time_base
            o.codec_context.width, o.codec_context.height, o.codec_context.pix_fmt = w, h, "yuv420p"
            o.codec_context.time_base = s.time_base
            # only for playing (paused frames come from the original): made quickly, and light for the browser to decode
            o.codec_context.options = {"preset": preset, "tune": "fastdecode", "crf": "23", "g": "30", "bf": "0",
                                       "threads": str(max(2, (os.cpu_count() or 4) // 2))}
            first = None
            for i, fr in enumerate(c.decode(s)):
                if stop.is_set():
                    raise InterruptedError
                if first is None:             # the original's color tags, for players that would guess otherwise
                    first, tags = fr.pts, color_tags(fr)
                    cc = o.codec_context
                    cc.color_range, cc.colorspace, cc.color_primaries, cc.color_trc = tags["range"], tags["matrix"], tags["primaries"], tags["transfer"]
                small = fr.reformat(width=w, height=h, format="yuv420p", interpolation="FAST_BILINEAR")
                small.pts, small.time_base = fr.pts - first, s.time_base
                small.pict_type = 0
                out.mux(o.encode(small))
                if i % 20 == 0:
                    progress(min(0.99, i / total))
            out.mux(o.encode(None))
        os.replace(tmp, dest)
        progress(1.0)
    finally:
        tmp.unlink(missing_ok=True)

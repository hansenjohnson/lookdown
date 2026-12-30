"""Frames and clips saved from the video: as they look in the program, with where and when they were taken.

A saved frame is the original's frame at full resolution, with the picture adjustments and annotations that are on
screen, as a JPEG with the camera's details in its EXIF and XMP metadata (and in a JSON file beside it).

A clip is the stretch between two moments, re-encoded from the originals so it starts and ends on the exact frames
asked for, across clips if it spans more than one (gaps between clips are left out). It has the picture adjustments
that show while playing, and the annotations that show while playing, drawn by the page frame by frame and sent here
as transparent pictures. Beside it, a subtitle file (.srt) gives the flight, UTC and local time, position, camera
height and heading as often as the flight log has them, every 0.5 s at most.

Picture adjustments follow the CSS filter functions the page uses (Filter Effects Module Level 1), in the same order.
"""
from __future__ import annotations

import io
import json
import math
import threading
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from PIL import Image

from . import __version__, branding, config, measure
from .media import FrameSource

SRT_STEP_S = 0.5           # subtitles change at most this often
MAX_CLIP_S = 600           # longest clip, in seconds


# ---------------------------------------------------------------- the picture as shown
def adjust(rgb: np.ndarray, p: dict | None, playing: bool) -> np.ndarray:
    """The picture adjustments of the Picture menu, as the page applies them: brightness, contrast, saturation, hue and
    invert, then (on paused frames only, as on screen) gamma and sharpening."""
    p = p or {}
    n = lambda k, d: d if p.get(k) is None else float(p[k])
    b, c, s, hue = n("brightness", 100) / 100, n("contrast", 100) / 100, n("saturate", 100) / 100, n("hue", 0)
    gamma, sharp = n("gamma", 1), n("sharpen", 0)
    slow = not playing and (gamma != 1 or sharp > 0)
    if b == 1 and c == 1 and s == 1 and not hue and not p.get("invert") and not slow:
        return rgb
    x = rgb.astype(np.float32) / 255
    if b != 1:
        x = np.clip(x * b, 0, 1)
    if c != 1:
        x = np.clip(x * c + (0.5 - 0.5 * c), 0, 1)
    if s != 1:
        m = np.array([[0.213 + 0.787 * s, 0.715 - 0.715 * s, 0.072 - 0.072 * s],
                      [0.213 - 0.213 * s, 0.715 + 0.285 * s, 0.072 - 0.072 * s],
                      [0.213 - 0.213 * s, 0.715 - 0.715 * s, 0.072 + 0.928 * s]], np.float32)
        x = np.clip(x @ m.T, 0, 1)
    if hue:
        co, si = math.cos(math.radians(hue)), math.sin(math.radians(hue))
        m = np.array([[0.213 + co * 0.787 - si * 0.213, 0.715 - co * 0.715 - si * 0.715, 0.072 - co * 0.072 + si * 0.928],
                      [0.213 - co * 0.213 + si * 0.143, 0.715 + co * 0.285 + si * 0.140, 0.072 - co * 0.072 - si * 0.283],
                      [0.213 - co * 0.213 - si * 0.787, 0.715 - co * 0.715 + si * 0.715, 0.072 + co * 0.928 + si * 0.072]], np.float32)
        x = np.clip(x @ m.T, 0, 1)
    if p.get("invert"):
        x = 1 - x
    if slow:
        if gamma != 1:
            x = np.power(x, 1 / gamma)
        if sharp > 0:            # a 3 x 3 kernel: the center 1 + 4a, its four neighbors -a; edges repeat
            e = np.pad(x, ((1, 1), (1, 1), (0, 0)), mode="edge")
            x = np.clip((1 + 4 * sharp) * x - sharp * (e[:-2, 1:-1] + e[2:, 1:-1] + e[1:-1, :-2] + e[1:-1, 2:]), 0, 1)
    return (x * 255 + 0.5).astype(np.uint8)


def composite(rgb: np.ndarray, overlay: bytes | Image.Image | None) -> np.ndarray:
    """The page's drawing (a transparent picture the size of the frame) over the frame."""
    if overlay is None:
        return rgb
    im = overlay if isinstance(overlay, Image.Image) else Image.open(io.BytesIO(overlay))
    im = im.convert("RGBA")
    if im.size != (rgb.shape[1], rgb.shape[0]):
        im = im.resize((rgb.shape[1], rgb.shape[0]), Image.LANCZOS)
    o = np.asarray(im, np.float32)
    a = o[..., 3:4] / 255
    return (rgb * (1 - a) + o[..., :3] * a + 0.5).astype(np.uint8)


def _rgb(fr, w=None, h=None) -> np.ndarray:
    """A decoded frame as RGB, with HD's colors read as HD (as the page's frames are)."""
    hd = {"src_colorspace": "ITU709"} if fr.height >= 720 and int(fr.colorspace) in (0, 2) else {}
    return fr.reformat(width=w or fr.width, height=h or fr.height, format="rgb24", **hd).to_ndarray()


# ---------------------------------------------------------------- where and when
def frame_meta(F, clip: dict, n: int, media_s: float, pose: dict, extra: dict) -> dict:
    """What a saved frame says about itself: the program, flight, clip, frame, UTC and the camera."""
    utc = pose.get("utc")
    return {"app": branding.NAME, "version": __version__, "flight": F.rec["name"], "clip": clip["name"], "video_file": clip["path"],
            "frame": n, "media_s": round(media_s, 6), "utc": None if utc is None else _iso(utc), **measure.camera_info(F, clip, pose),
            "altitude_note": "Camera height above the sea surface, as this program worked it out (see height_source).", **extra}


def _iso(utc: float, tz_h: float = 0, ms: int = 3) -> str:
    d = datetime.fromtimestamp(round(utc + tz_h * 3600, ms), tz=timezone.utc)      # rounded first, so .96 s isn't shown as .0
    return d.strftime("%Y-%m-%dT%H:%M:%S") + (f".{d.microsecond // 10 ** (6 - ms):0{ms}d}" if ms else "") + ("Z" if not tz_h else "")


def _safe(s: str) -> str:
    import re
    return re.sub(r"[^\w.-]+", "_", str(s)).strip("_")[:80] or "x"


def save_frame(F, clip: dict, src: FrameSource, media_s: float, folder: Path, picture: dict | None, overlay: bytes | None) -> Path:
    """The frame on screen at `media_s`, as shown, in `folder`."""
    from .export import save_jpeg
    n = src.frame_at(media_s)
    exact = src.time_of(n)
    with src.lock:
        rgb = _rgb(src._decode(n))
    rgb = composite(adjust(rgb, picture, playing=False), overlay)
    pose = F.pose(clip, exact)
    meta = frame_meta(F, clip, n, exact, pose, {"annotations_drawn": overlay is not None, "picture_adjustments": _adjusted(picture)})
    out = folder
    when = _iso(pose["utc"], ms=1).replace(":", "").replace("-", "").replace("Z", "") if pose.get("utc") is not None else f"f{n}"
    path = out / f"{_safe(F.rec['name'])}_{when}_{_safe(Path(clip['name']).stem)}_f{n}.jpg"
    save_jpeg(Image.fromarray(rgb), path, meta)
    path.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return path


def _adjusted(p: dict | None) -> dict:
    defaults = {"brightness": 100, "contrast": 100, "saturate": 100, "hue": 0, "gamma": 1, "sharpen": 0, "invert": False}
    return {k: v for k, v in (p or {}).items() if k in defaults and v not in (None, defaults[k])}


# ---------------------------------------------------------------- clips
def plan(F, sources, segments: list) -> list[dict]:
    """Every frame of a clip, in order: [{clip, n, media_s}]. segments: [{clip, a, b}] in media seconds, in order.
    sources(clip) gives a clip's FrameSource."""
    frames, total = [], 0.0
    fps = None
    for sg in segments:
        c = F.clip(sg["clip"])
        a, b = float(sg["a"]), float(sg["b"])
        if not b > a:
            continue
        total += b - a
        if total > MAX_CLIP_S + 1:
            raise ValueError(f"A clip can be up to {MAX_CLIP_S // 60} minutes long.")
        r = Fraction(*c["media"]["fps"])
        if fps is not None and r != fps:
            raise ValueError("The clips in that stretch have different frame rates, so they can't be joined: export each on its own.")
        fps = r
        s = sources(c)
        n0, n1 = s.frame_at(a), s.frame_at(max(a, b - 2e-3))      # the last frame that starts before b
        frames += [{"clip": c["id"], "n": n, "media_s": s.time_of(n)} for n in range(n0, n1 + 1)]
    if not frames:
        raise ValueError("There is no video between the start and the end.")
    return frames


def out_size(w: int, h: int, size: str) -> tuple[int, int]:
    """The clip's size: the original's, or at most 1080 high; always even."""
    if size == "1080" and h > 1080:
        w, h = w * 1080 / h, 1080
    return int(round(w / 2) * 2), int(round(h / 2) * 2)


def srt_text(F, clip: dict, media_s: float) -> str:
    """Three lines: the flight and clip; UTC and local time; position, camera height and heading."""
    pose = F.pose(clip, media_s)
    lines = [f"{F.rec['name']} · {clip['name']}"]
    if pose.get("utc") is not None:
        tz = F.rec.get("tz_h") or 0
        zone = "UTC" + (f"{'+' if tz > 0 else '−'}{abs(tz):g}" if tz else "")
        lines.append(f"{_iso(pose['utc'], ms=1).replace('T', ' ').replace('Z', '')} UTC · {_iso(pose['utc'], tz, 1)[11:]} local ({zone})")
    else:
        lines.append("No time")
    if pose.get("position"):
        lat, lon = pose["lat"], pose["lon"]
        lines.append(f"{abs(lat):.6f}° {'N' if lat >= 0 else 'S'}, {abs(lon):.6f}° {'E' if lon >= 0 else 'W'} · "
                     f"camera {pose['height']:.1f} m up · heading {pose['heading']:.0f}°")
    else:
        lines.append("No position (outside the flight log)")
    return "\n".join(lines)


def srt_step(F) -> float:
    """How often the subtitles change: as often as the flight log has positions, but at most every SRT_STEP_S."""
    t = (F.log or {}).get("t")
    if t is None or len(t) < 3:
        return 1.0
    dt = float(np.median(np.diff(t)))
    return min(1.0, max(SRT_STEP_S, dt))


def _stamp(s: float) -> str:
    ms = int(round(s * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_srt(F, frames: list, fps: Fraction, path: Path) -> None:
    step, dur = srt_step(F), len(frames) / float(fps)
    out, k, t = [], 1, 0.0
    while t < dur - 1e-6:
        f = frames[min(len(frames) - 1, int(t * float(fps) + 1e-6))]
        out.append(f"{k}\n{_stamp(t)} --> {_stamp(min(dur, t + step))}\n{srt_text(F, F.clip(f['clip']), f['media_s'])}\n")
        k, t = k + 1, t + step
    path.write_text("\n".join(out), encoding="utf-8")


def encode(F, paths, frames: list, dest: Path, size: str, picture: dict | None, overlays: dict, srt: bool,
           progress, stop: threading.Event) -> dict:
    """Write the clip: H.264 (high quality), the frames asked for, as shown while playing. overlays: frame index ->
    PNG bytes (or the index of an earlier frame with the same drawing). paths(clip) gives a clip's video file."""
    first = F.clip(frames[0]["clip"])
    fps = Fraction(*first["media"]["fps"])
    W, H = out_size(first["media"]["width"], first["media"]["height"], size)
    tmp = dest.with_suffix(".part.mp4")
    srcs: dict[str, FrameSource] = {}
    cached: tuple[bytes, Image.Image] | None = None
    try:
        with av.open(str(tmp), "w", format="mp4", options={"movflags": "faststart"}) as out:
            o = out.add_stream("libx264", rate=fps)
            o.codec_context.width, o.codec_context.height, o.codec_context.pix_fmt = W, H, "yuv420p"
            o.codec_context.time_base = 1 / fps
            o.codec_context.options = {"preset": "medium", "crf": "18",
                                       **({"x264-params": "colorprim=bt709:transfer=bt709:colormatrix=bt709"} if H >= 720 else {})}
            for i, f in enumerate(frames):
                if stop.is_set():
                    raise InterruptedError
                cid = f["clip"]
                if cid not in srcs:
                    for s in srcs.values():
                        s.close()
                    srcs = {cid: FrameSource(paths(F.clip(cid)))}       # its own reader, read straight through
                s = srcs[cid]
                rgb = _rgb(s._decode(f["n"]), W, H)
                rgb = adjust(rgb, picture, playing=True)
                ov = overlays.get(i)
                while isinstance(ov, int):           # the same drawing as an earlier frame
                    ov = overlays.get(ov)
                if ov is not None:
                    if cached is None or cached[0] is not ov:        # decoded once for a run of frames with the same drawing
                        im = Image.open(io.BytesIO(ov)).convert("RGBA")
                        cached = (ov, im if im.size == (W, H) else im.resize((W, H), Image.LANCZOS))
                    rgb = composite(rgb, cached[1])
                vf = av.VideoFrame.from_ndarray(rgb, format="rgb24")
                vf = vf.reformat(format="yuv420p", **({"dst_colorspace": "ITU709"} if H >= 720 else {}))
                vf.pts = i
                out.mux(o.encode(vf))
                if i % 5 == 0:
                    progress(0.97 * i / len(frames))
            out.mux(o.encode(None))
        config.replace(tmp, dest)
        got = {"video": str(dest), "frames": len(frames), "seconds": round(len(frames) / float(fps), 3), "size": [W, H]}
        if srt:
            write_srt(F, frames, fps, dest.with_suffix(".srt"))
            got["subtitles"] = str(dest.with_suffix(".srt"))
        progress(1.0)
        return got
    finally:
        for s in srcs.values():
            s.close()
        tmp.unlink(missing_ok=True)

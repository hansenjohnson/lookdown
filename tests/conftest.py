import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import av
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ["APP_SETTINGS_DIR"] = tempfile.mkdtemp()



@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    """Each test gets this computer's settings and projects folder to itself."""
    monkeypatch.setenv("APP_SETTINGS_DIR", str(tmp_path / "settings"))


LAT, LON = 47.80, -63.89
T0 = datetime(2026, 8, 14, 20, 42, 0, tzinfo=timezone.utc).timestamp()


def fly(t):
    """A made-up flight: (lat, lon, height, heading, pitch) at t seconds."""
    t = np.asarray(t, float)
    return (LAT + 4e-4 * np.sin(t / 25) + 3e-6 * t, LON + 6e-4 * np.sin(t / 40),
            np.clip(t, 0, 12) + 3 * np.sin(t / 9) * (t > 12), (300 + 80 * np.sin(t / 30)) % 360, np.where(t < 60, -6.0, -90.0))


@pytest.fixture
def make_video():
    def make(path, n=90, fps=30, size=(320, 180), created="2026-08-14T20:41:50.000000Z", bframes=2):
        """A video whose frame number can be read from its picture: ten bars, black or white, are its binary digits."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with av.open(str(path), "w", format="mov" if path.suffix.lower() == ".mov" else "mp4") as c:
            if created:
                c.metadata["creation_time"] = created
            s = c.add_stream("libx264", rate=fps)
            k = s.codec_context
            k.width, k.height, k.pix_fmt = *size, "yuv420p"
            s.codec_context.options = {"crf": "10", "g": "25", "bf": str(bframes)}
            for i in range(n):
                bits = np.array([230 if i >> b & 1 else 25 for b in range(10)], np.uint8)
                img = np.repeat(np.repeat(bits, size[0] // 10)[None, :, None], size[1], 0).repeat(3, 2)
                c.mux(s.encode(av.VideoFrame.from_ndarray(np.ascontiguousarray(img), format="rgb24")))
            c.mux(s.encode(None))
        return path
    return make


def write_airdata(path, start=T0, seconds=200, step=0.1, feet=True):
    k, u = (0.3048, "feet") if feet else (1.0, "meters")
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [f"time(millisecond),datetime(utc),latitude,longitude,height_above_takeoff({u}),speed({'mph' if feet else 'm/s'}),satellites,isVideo,"
            " compass_heading(degrees),gimbal_heading(degrees),gimbal_pitch(degrees),gimbal_roll(degrees),battery_percent"]
    for i in range(int(seconds / step)):
        s = i * step
        la, lo, h, hd, p = (float(x) for x in fly(s))
        rows.append(f"{round(s * 1000)},{datetime.fromtimestamp(start + s, timezone.utc):%Y-%m-%d %H:%M:%S},{la},{lo},{h / k},{0},12,1,{hd},{hd},{p},0,{95 - int(s // 20)}")
    path.write_text("\n".join(rows) + "\n")
    return path


def write_srt(path, start, seconds=100, fps=30, tz=-3, zoom=None):
    """An SRT whose camera clock reads `start` + tz hours when the flight's own time is start - T0. zoom: (from, to, focal_len)
    in media seconds, a stretch filmed zoomed in (focal_len 24 otherwise)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    out = []

    def hms(x):
        ms = round(x * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    for i in range(int(seconds * fps)):
        s = i / fps
        la, lo, h, *_ = (float(x) for x in fly(start - T0 + s))
        w = datetime.fromtimestamp(start + s + tz * 3600, timezone.utc)
        out.append(f"{i + 1}\n{hms(s)} --> {hms(s + 1 / fps)}\n<font size=\"28\">FrameCnt: {i + 1}, DiffTime: 33ms\n{w:%Y-%m-%d %H:%M:%S}.{w.microsecond // 1000:03d}\n"
                   f"[iso: 400] [focal_len: {zoom[2] if zoom and zoom[0] <= s < zoom[1] else 24:.2f}] [latitude: {la:.5f}] [longitude: {lo:.5f}] [rel_alt: {h:.3f} abs_alt: 1.0] </font>\n")
    path.write_text("\n".join(out))
    return path


def write_lidar(path, start=T0, late=0.0, launch=2.0, seconds=200):
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = ["# GPS and Laser", "#gmt_date\tgmt_time\tlongitude\tlatitude\tlaser_altitude_cm\ttilt_deg"]
    for s in range(-20, seconds + 20):
        la, lo, h, *_ = (float(x) for x in fly(np.clip(s - late, 0, seconds)))
        rng = 13000 if s % 3 else (h + launch) * 100
        rows.append(f"{datetime.fromtimestamp(start + s, timezone.utc):%Y/%m/%d\t%H:%M:%S}\t{lo:.6f}\t{la:.6f}\t{rng:.0f}\t0.0")
    path.write_text("\n".join(rows) + "\n")
    return path


# The server refuses changes without the X-App header (the program's pages send it), so test clients send it by
# default, as the pages do. A test of the refusal passes headers={}.
from aiohttp import test_utils as _tu  # noqa: E402

_client_init = _tu.TestClient.__init__


def _with_header(self, *a, **kw):
    kw.setdefault("headers", {"X-App": "1"})
    _client_init(self, *a, **kw)


_tu.TestClient.__init__ = _with_header

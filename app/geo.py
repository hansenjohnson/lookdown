"""Camera geometry: from a pixel to a place on the sea surface.

Local frame: east, north, up (meters), with the sea surface at up = 0 and the camera straight above
the origin. Camera frame: x right, y down, z forward. The surface is treated as flat, which is
exact enough within a few hundred meters.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np

MIN_DEPRESSION_DEG = 3.0      # nearer the horizon than this, a tiny tilt error moves the point too far to be useful


def meters_per_degree(lat: float) -> tuple[float, float]:
    """(north, east) meters per degree on the WGS 84 ellipsoid."""
    a, e2 = 6378137.0, 6.69437999014e-3
    s = math.sin(math.radians(lat))
    w = 1 - e2 * s * s
    return math.radians(a * (1 - e2) / w ** 1.5), math.radians(a / math.sqrt(w) * math.cos(math.radians(lat)))


def offset(lat: float, lon: float, east: float, north: float) -> tuple[float, float]:
    n, e = meters_per_degree(lat)
    return lat + north / n, lon + east / e


def to_local(lat, lon, lat0: float, lon0: float):
    n, e = meters_per_degree(lat0)
    return (np.asarray(lon) - lon0) * e, (np.asarray(lat) - lat0) * n


@dataclass
class Camera:
    """A pinhole camera with optional Brown-Conrady lens distortion, in pixels of the full frame."""
    width: int
    height: int
    f: float
    cx: float
    cy: float
    dist: tuple = field(default=(0.0, 0.0, 0.0, 0.0, 0.0))      # k1 k2 p1 p2 k3

    @classmethod
    def from_lens(cls, width: int, height: int, focal_mm: float, sensor_width_mm: float, used_width: float = 1.0,
                  dist=()) -> "Camera":
        """used_width: the share of the sensor's width that this recording mode uses (1 = all of it)."""
        d = tuple(float(x) for x in dist)[:5]
        return cls(width, height, focal_mm / (sensor_width_mm * used_width) * width, width / 2, height / 2,
                   d + (0.0,) * (5 - len(d)))

    def ray(self, x: float, y: float) -> np.ndarray:
        xd, yd = (x - self.cx) / self.f, (y - self.cy) / self.f
        k1, k2, p1, p2, k3 = self.dist
        u, v = xd, yd
        if any(self.dist):
            for _ in range(12):
                r2 = u * u + v * v
                radial = 1 + r2 * (k1 + r2 * (k2 + r2 * k3))
                u = (xd - (2 * p1 * u * v + p2 * (r2 + 2 * u * u))) / radial
                v = (yd - (p1 * (r2 + 2 * v * v) + 2 * p2 * u * v)) / radial
        return np.array([u, v, 1.0])

    def project(self, d) -> tuple[float, float] | None:
        """The pixel a direction in the camera's frame falls on (with the lens's distortion), or None behind the camera."""
        if d[2] <= 1e-6:
            return None
        u, v = d[0] / d[2], d[1] / d[2]
        k1, k2, p1, p2, k3 = self.dist
        if any(self.dist):
            r2 = u * u + v * v
            radial = 1 + r2 * (k1 + r2 * (k2 + r2 * k3))
            u, v = u * radial + 2 * p1 * u * v + p2 * (r2 + 2 * u * u), v * radial + p1 * (r2 + 2 * v * v) + 2 * p2 * u * v
        return float(self.cx + self.f * u), float(self.cy + self.f * v)


def rotation(heading: float, pitch: float, roll: float) -> np.ndarray:
    """Camera to east-north-up. Heading is from true north; pitch -90 looks straight down;
    positive roll drops the right-hand side of the picture's horizon reference (camera rolled clockwise)."""
    h, p, r = (math.radians(x) for x in (heading, pitch, roll))
    fwd = np.array([math.sin(h) * math.cos(p), math.cos(h) * math.cos(p), math.sin(p)])
    right = np.array([math.cos(h), -math.sin(h), 0.0])
    down = np.cross(fwd, right)
    return np.column_stack([right * math.cos(r) + down * math.sin(r), down * math.cos(r) - right * math.sin(r), fwd])


def to_surface(ray: np.ndarray, rot: np.ndarray, height: float) -> tuple[float, float] | None:
    """(east, north) meters from the point under the camera, or None at or near the horizon."""
    d = rot @ ray
    if height <= 0 or -d[2] / np.linalg.norm(d) < math.sin(math.radians(MIN_DEPRESSION_DEG)):
        return None
    return float(d[0] / -d[2] * height), float(d[1] / -d[2] * height)


def sun_position(t: float, lat: float, lon: float) -> tuple[float, float]:
    """(true bearing, elevation) of the sun in degrees, good to about 0.02 degrees."""
    n = (datetime.fromtimestamp(t, timezone.utc) - datetime(2000, 1, 1, 12, tzinfo=timezone.utc)).total_seconds() / 86400
    mean, anom = math.radians((280.460 + 0.9856474 * n) % 360), math.radians((357.528 + 0.9856003 * n) % 360)
    lam = mean + math.radians(1.915) * math.sin(anom) + math.radians(0.020) * math.sin(2 * anom)
    obl = math.radians(23.439 - 4e-7 * n)
    ra, dec = math.atan2(math.cos(obl) * math.sin(lam), math.cos(lam)), math.asin(math.sin(obl) * math.sin(lam))
    ha = math.radians((18.697374558 + 24.06570982441908 * n) % 24 * 15 + lon) - ra
    la = math.radians(lat)
    el = math.asin(math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(ha))
    az = math.atan2(-math.sin(ha), math.tan(dec) * math.cos(la) - math.sin(la) * math.cos(ha))
    return math.degrees(az) % 360, math.degrees(el)


def declination(t: float, lat: float, lon: float) -> float | None:
    """Magnetic declination, degrees east positive, from the World Magnetic Model; None if it isn't available."""
    try:
        from pygeomag import GeoMag
        d = datetime.fromtimestamp(t, timezone.utc)
        year = d.year + (d.timetuple().tm_yday - 1) / 365.25
        return float(GeoMag().calculate(glat=lat, glon=lon, alt=0, time=year).d)
    except Exception:       # the model's dates may not cover the flight
        return None

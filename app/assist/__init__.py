"""Suggestions for the next step of a follow: where the animal is, which way it faces, and its state.

Nothing here makes suggestions yet. This is where they plug in later: dead reckoning from the
steps before, a detector that finds the blowholes in the frame, or both together.

A proposer is a function registered under a name:

    @register("dead_reckoning", version="1")
    def guess(ctx: Context) -> Suggestion | None: ...

It gets a Context and returns a Suggestion (or None), in pixels of the original frame of the
step's clip. The app shows suggestions hollow, a person accepts (Enter) or corrects them, and the
step records "accepted:<name>" or "corrected:<name>" as its source. Suggestions are never stored
as if a person had made them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

PROPOSERS: dict[str, tuple[str, Callable]] = {}


@dataclass
class Context:
    flight: object                  # app.flight.Flight: clocks, poses, flight.locate() and the camera model
    follow: dict                    # the follow as stored
    steps: list                     # the follow's steps so far, worked out (positions, headings, UTC), in order
    k: int                          # the step wanted
    utc: float                      # its moment on the UTC grid
    clip: dict                      # the clip and media time that show it
    media_s: float
    frame: Callable = field(repr=False, default=None)   # frame() -> the original frame as an RGB numpy array, read on demand


@dataclass
class Suggestion:
    method: str
    state: str | None = None        # "above", "below" or "out"
    points: dict | None = None      # {"blowholes": [x, y], "rostrum": [x, y]}
    heading: list | None = None     # [[x, y] head end, [x, y] tail end]
    confidence: float | None = None  # 0-1, the proposer's own


def register(name: str, version: str = "1"):
    def wrap(f):
        PROPOSERS[name] = (version, f)
        return f
    return wrap


def propose(ctx: Context) -> list[dict]:
    """Every proposer's suggestion for one step. A proposer that fails is skipped, not fatal."""
    out = []
    for name, (version, f) in PROPOSERS.items():
        try:
            s = f(ctx)
        except Exception:      # a suggestion is a convenience: never let one break annotating
            continue
        if s is not None:
            out.append({**s.__dict__, "method": f"{name}.{version}"})
    return out

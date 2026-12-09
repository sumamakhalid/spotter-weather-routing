"""Checkpoints along a route, with the truck's estimated arrival time at each."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List

from .geo import Coord, lerp, locate, point_at
from .routing import Route

ALLOWED_INTERVALS = (10, 25, 50)


@dataclass
class Checkpoint:
    index: int
    mile: float
    coord: Coord
    eta: datetime
    elapsed_s: float


def time_at_mile(route: Route, cum_seconds: List[float], mile: float) -> float:
    """Seconds from departure until the truck reaches ``mile`` (linear within a segment)."""
    i, t = locate(route.cum_mi, mile)
    return lerp(cum_seconds[i], cum_seconds[i + 1], t)


def build_checkpoints(route: Route, departure: datetime, interval_mi: float) -> List[Checkpoint]:
    """Checkpoints at 0, interval, 2*interval, ... and always at the destination.

    The last regular checkpoint is skipped when it would sit within a quarter of an
    interval of the destination, so the final stretch is not double-sampled.
    """
    if interval_mi <= 0:
        raise ValueError("interval must be positive")
    total = route.cum_mi[-1]
    cum_s = route.cum_seconds

    miles: List[float] = []
    m = 0.0
    while m < total - interval_mi * 0.25:
        miles.append(m)
        m += interval_mi
    miles.append(total)

    out = []
    for idx, mile in enumerate(miles):
        elapsed = time_at_mile(route, cum_s, mile)
        out.append(
            Checkpoint(
                index=idx,
                mile=mile,
                coord=point_at(route.coords, route.cum_mi, mile),
                eta=departure + timedelta(seconds=elapsed),
                elapsed_s=elapsed,
            )
        )
    return out


def stretches(checkpoints: List[Checkpoint]) -> List[tuple]:
    """Road each checkpoint is responsible for: halfway to its neighbours.

    Returns ``(start_mile, end_mile)`` per checkpoint. Together they cover the
    whole route exactly once, so miles-at-each-risk-level add up to the route length.
    """
    n = len(checkpoints)
    out = []
    for i, cp in enumerate(checkpoints):
        start = cp.mile if i == 0 else (checkpoints[i - 1].mile + cp.mile) / 2
        end = cp.mile if i == n - 1 else (cp.mile + checkpoints[i + 1].mile) / 2
        out.append((start, end))
    return out

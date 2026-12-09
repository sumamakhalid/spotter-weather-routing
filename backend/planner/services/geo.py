"""Small geometry helpers. All coordinates are (lng, lat) tuples, matching GeoJSON."""

from __future__ import annotations

import math
from bisect import bisect_right
from typing import List, Sequence, Tuple

Coord = Tuple[float, float]

EARTH_RADIUS_MI = 3958.7613
MILES_PER_DEG_LAT = 69.0


def haversine_mi(p: Coord, q: Coord) -> float:
    """Great-circle distance in miles between two (lng, lat) points."""
    lng1, lat1 = math.radians(p[0]), math.radians(p[1])
    lng2, lat2 = math.radians(q[0]), math.radians(q[1])
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(h)))


def cumulative_distances(coords: Sequence[Coord]) -> List[float]:
    """Running distance in miles at each vertex; first element is 0."""
    out = [0.0]
    for i in range(1, len(coords)):
        out.append(out[-1] + haversine_mi(coords[i - 1], coords[i]))
    return out


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_coord(p: Coord, q: Coord, t: float) -> Coord:
    return (lerp(p[0], q[0], t), lerp(p[1], q[1], t))


def locate(cum: Sequence[float], d: float) -> Tuple[int, float]:
    """Find the segment containing distance ``d``.

    Returns ``(i, t)`` where the point lies between vertex ``i`` and ``i + 1`` at
    fraction ``t``. Distances outside the line are clamped to its ends.
    """
    n = len(cum)
    if n < 2 or d <= 0:
        return 0, 0.0
    if d >= cum[-1]:
        return n - 2, 1.0
    i = bisect_right(cum, d) - 1
    i = max(0, min(i, n - 2))
    seg = cum[i + 1] - cum[i]
    t = 0.0 if seg <= 0 else (d - cum[i]) / seg
    return i, t


def point_at(coords: Sequence[Coord], cum: Sequence[float], d: float) -> Coord:
    if len(coords) == 1:
        return coords[0]
    i, t = locate(cum, d)
    return lerp_coord(coords[i], coords[i + 1], t)


def slice_line(coords: Sequence[Coord], cum: Sequence[float], d0: float, d1: float) -> List[Coord]:
    """Part of the line between distances d0 and d1 (inclusive, interpolated ends)."""
    if d1 < d0:
        d0, d1 = d1, d0
    i0, t0 = locate(cum, d0)
    i1, t1 = locate(cum, d1)
    start = lerp_coord(coords[i0], coords[i0 + 1], t0)
    end = lerp_coord(coords[i1], coords[i1 + 1], t1)
    middle = list(coords[i0 + 1 : i1 + 1])
    return [start, *middle, end]


def bearing_deg(p: Coord, q: Coord) -> float:
    lng1, lat1 = math.radians(p[0]), math.radians(p[1])
    lng2, lat2 = math.radians(q[0]), math.radians(q[1])
    y = math.sin(lng2 - lng1) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(lng2 - lng1)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def destination(p: Coord, bearing: float, dist_mi: float) -> Coord:
    """Point reached from ``p`` travelling ``dist_mi`` along ``bearing`` degrees."""
    lng1, lat1 = math.radians(p[0]), math.radians(p[1])
    brg = math.radians(bearing)
    ang = dist_mi / EARTH_RADIUS_MI
    lat2 = math.asin(math.sin(lat1) * math.cos(ang) + math.cos(lat1) * math.sin(ang) * math.cos(brg))
    lng2 = lng1 + math.atan2(
        math.sin(brg) * math.sin(ang) * math.cos(lat1),
        math.cos(ang) - math.sin(lat1) * math.sin(lat2),
    )
    return ((math.degrees(lng2) + 540) % 360 - 180, math.degrees(lat2))


def _project(p: Coord, lat0_cos: float) -> Tuple[float, float]:
    """Local equirectangular projection in miles."""
    return (p[0] * lat0_cos * MILES_PER_DEG_LAT, p[1] * MILES_PER_DEG_LAT)


def point_segment_distance_mi(p: Coord, a: Coord, b: Coord) -> float:
    lat0_cos = math.cos(math.radians(p[1]))
    px, py = _project(p, lat0_cos)
    ax, ay = _project(a, lat0_cos)
    bx, by = _project(b, lat0_cos)
    dx, dy = bx - ax, by - ay
    seg2 = dx * dx + dy * dy
    t = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(px - cx, py - cy)


def simplify(coords: Sequence[Coord], tolerance_mi: float = 0.05) -> List[Coord]:
    """Douglas-Peucker simplification (iterative) with a tolerance in miles."""
    n = len(coords)
    if n <= 2:
        return list(coords)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        start, end = stack.pop()
        if end <= start + 1:
            continue
        max_d, idx = -1.0, -1
        a, b = coords[start], coords[end]
        for i in range(start + 1, end):
            d = point_segment_distance_mi(coords[i], a, b)
            if d > max_d:
                max_d, idx = d, i
        if max_d > tolerance_mi:
            keep[idx] = True
            stack.append((start, idx))
            stack.append((idx, end))
    return [c for c, k in zip(coords, keep) if k]


def resample(coords: Sequence[Coord], cum: Sequence[float], count: int) -> List[Coord]:
    """``count`` points evenly spaced along the line (ends included)."""
    if count < 2 or cum[-1] == 0:
        return [coords[0]]
    step = cum[-1] / (count - 1)
    return [point_at(coords, cum, i * step) for i in range(count)]


def min_distance_to_line(p: Coord, line: Sequence[Coord]) -> float:
    if len(line) == 1:
        return haversine_mi(p, line[0])
    return min(point_segment_distance_mi(p, line[i], line[i + 1]) for i in range(len(line) - 1))

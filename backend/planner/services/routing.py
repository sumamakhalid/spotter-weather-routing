"""Route options from a third-party routing API (Mapbox Directions or OSRM).

Both APIs share the OSRM response format. We ask for alternatives; when the API
returns fewer than three distinct routes (common on long trips), we generate
extra candidates by forcing the route through a "via" point offset to either side
of the direct line, and keep the ones that are genuinely different.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from . import config
from .geo import (
    Coord,
    bearing_deg,
    cumulative_distances,
    destination,
    haversine_mi,
    min_distance_to_line,
    point_at,
    resample,
    simplify,
)
from .http import ProviderError, get_json

METERS_PER_MILE = 1609.344

# A candidate counts as a duplicate when this share of it lies within
# OVERLAP_RADIUS_MI of an already accepted route.
OVERLAP_RADIUS_MI = 1.5
DUPLICATE_OVERLAP = 0.85
# Reject generated detours much slower than the fastest route.
MAX_DETOUR_RATIO = 1.6
# Perpendicular offsets for via points, as a share of the straight-line distance.
VIA_OFFSETS = (0.18, -0.18, 0.32, -0.32)


@dataclass
class Route:
    coords: List[Coord]
    distance_mi: float
    duration_s: float  # truck-adjusted
    api_duration_s: float
    seg_durations: List[float]  # seconds for each coords[i] -> coords[i+1]
    summary: str
    source: str  # "api" or "via"
    cum_mi: List[float] = field(default_factory=list)

    @property
    def cum_seconds(self) -> List[float]:
        out = [0.0]
        for d in self.seg_durations:
            out.append(out[-1] + d)
        return out


def _provider_url(waypoints: Sequence[Coord]) -> tuple:
    path = ";".join(f"{lng:.6f},{lat:.6f}" for lng, lat in waypoints)
    # steps=true is what makes the APIs fill in each leg's road-name summary.
    common = {"geometries": "geojson", "overview": "full", "steps": "true"}
    if config.MAPBOX_TOKEN:
        url = f"https://api.mapbox.com/directions/v5/mapbox/driving/{path}"
        params = {
            **common,
            "annotations": "duration,distance",
            "alternatives": "true" if len(waypoints) == 2 else "false",
            "access_token": config.MAPBOX_TOKEN,
        }
        return url, params, "Mapbox Directions"
    url = f"{config.OSRM_URL}/route/v1/driving/{path}"
    params = {
        **common,
        "annotations": "duration,distance",
        "alternatives": "3" if len(waypoints) == 2 else "false",
    }
    return url, params, "OSRM"


def _parse_route(raw: dict, source: str) -> Optional[Route]:
    coords = [(float(c[0]), float(c[1])) for c in raw.get("geometry", {}).get("coordinates", [])]
    if len(coords) < 2:
        return None
    api_duration = float(raw.get("duration") or 0.0)

    seg_durations: List[float] = []
    for leg in raw.get("legs", []):
        seg_durations.extend(float(x) for x in (leg.get("annotation") or {}).get("duration", []))

    if len(seg_durations) == len(coords) - 1 and source == "via":
        coords, seg_durations = remove_backtracks(coords, seg_durations)

    cum = cumulative_distances(coords)
    if len(seg_durations) != len(coords) - 1:
        # No usable annotations: spread the total time by distance.
        total = cum[-1] or 1.0
        seg_durations = [api_duration * (cum[i + 1] - cum[i]) / total for i in range(len(coords) - 1)]

    # Truck adjustment: no segment faster than TRUCK_MAX_MPH.
    adjusted = []
    for i, dur in enumerate(seg_durations):
        miles = cum[i + 1] - cum[i]
        min_dur = miles / config.TRUCK_MAX_MPH * 3600.0
        adjusted.append(max(dur, min_dur))

    summary = ", ".join(s for s in (leg.get("summary", "") for leg in raw.get("legs", [])) if s)
    return Route(
        coords=coords,
        distance_mi=cum[-1],
        duration_s=sum(adjusted),
        api_duration_s=api_duration,
        seg_durations=adjusted,
        summary=summary,
        source=source,
        cum_mi=cum,
    )


def remove_backtracks(coords: List[Coord], seg_durations: List[float]):
    """Drop out-and-back spurs (a forced via point on a side road).

    When a route drives to a point and returns the same way it revisits the
    exact same road nodes, so any loop between two visits of a node is cut.
    """
    out_coords: List[Coord] = []
    out_durs: List[float] = []
    seen = {}
    for i, c in enumerate(coords):
        key = (round(c[0], 6), round(c[1], 6))
        if key in seen:
            j = seen[key]
            for dropped in out_coords[j + 1 :]:
                seen.pop((round(dropped[0], 6), round(dropped[1], 6)), None)
            del out_coords[j + 1 :]
            del out_durs[j:]
        else:
            seen[key] = len(out_coords)
            out_coords.append(c)
        if i < len(seg_durations):
            out_durs.append(seg_durations[i])
    # out_durs has one entry per kept vertex (the segment leaving it); the last is unused.
    return out_coords, out_durs[: len(out_coords) - 1]


def _fetch(waypoints: Sequence[Coord], source: str) -> List[Route]:
    url, params, provider = _provider_url(waypoints)
    data = get_json(url, params, provider=provider, timeout=25)
    code = data.get("code")
    if code != "Ok":
        if code in ("NoRoute", "NoSegment"):
            return []
        raise ProviderError(provider, data.get("message") or str(code))
    routes = [_parse_route(r, source) for r in data.get("routes", [])]
    return [r for r in routes if r is not None]


def _is_duplicate(candidate: Route, accepted: Sequence[Route]) -> bool:
    samples = resample(candidate.coords, candidate.cum_mi, 40)
    for other in accepted:
        line = simplify(other.coords, 0.3)
        near = sum(1 for p in samples if min_distance_to_line(p, line) <= OVERLAP_RADIUS_MI)
        if near / len(samples) >= DUPLICATE_OVERLAP:
            return True
    return False


def via_points(origin: Coord, dest: Coord, fastest: Optional[Route]) -> List[Coord]:
    """Points to either side of the trip, used to force alternative routes."""
    straight = haversine_mi(origin, dest)
    if fastest is not None:
        midpoint = point_at(fastest.coords, fastest.cum_mi, fastest.cum_mi[-1] / 2)
    else:
        midpoint = ((origin[0] + dest[0]) / 2, (origin[1] + dest[1]) / 2)
    heading = bearing_deg(origin, dest)
    points = []
    for share in VIA_OFFSETS:
        side = 90 if share > 0 else -90
        points.append(destination(midpoint, heading + side, abs(share) * straight))
    return points


def get_routes(origin: Coord, dest: Coord, wanted: int = config.ROUTE_OPTIONS) -> List[Route]:
    if haversine_mi(origin, dest) < 1:
        raise ValueError("Origin and destination are less than a mile apart.")

    routes: List[Route] = []
    for r in _fetch([origin, dest], "api"):
        if not routes or not _is_duplicate(r, routes):
            routes.append(r)
    if not routes:
        raise ProviderError("routing", "No drivable route found between these places.")

    if len(routes) < wanted:
        fastest = min(routes, key=lambda r: r.duration_s)
        candidates = via_points(origin, dest, fastest)
        with ThreadPoolExecutor(max_workers=len(candidates)) as pool:
            results = list(pool.map(lambda v: _safe_fetch([origin, v, dest]), candidates))
        for found in results:
            for r in found:
                if len(routes) >= wanted:
                    break
                if r.duration_s > fastest.duration_s * MAX_DETOUR_RATIO:
                    continue
                if not _is_duplicate(r, routes):
                    routes.append(r)

    routes.sort(key=lambda r: r.duration_s)
    return routes[:wanted]


def _safe_fetch(waypoints: Sequence[Coord]) -> List[Route]:
    try:
        return _fetch(waypoints, "via")
    except ProviderError:
        return []

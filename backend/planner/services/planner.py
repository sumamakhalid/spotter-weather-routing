"""Orchestrates a full trip plan: routes -> checkpoints -> weather -> risk -> recommendation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Tuple

from . import routing, weather
from .checkpoints import Checkpoint, build_checkpoints, stretches
from .geo import Coord, bearing_deg, destination, point_at, simplify, slice_line
from .recommend import recommend, summarize
from .risk import LEVEL_NAMES, assess

ROUTE_IDS = "ABC"
DISPLAY_TOLERANCE_MI = 0.03  # geometry simplification for the map (~50 m)


@dataclass
class TripRequest:
    origin: Coord
    destination: Coord
    departure: datetime  # timezone-aware
    load_lb: float
    interval_mi: int


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def _round_coords(coords: List[Coord]) -> List[List[float]]:
    return [[round(c[0], 5), round(c[1], 5)] for c in coords]


def plan_trip(req: TripRequest) -> dict:
    routes = routing.get_routes(req.origin, req.destination)

    per_route_cps: List[List[Checkpoint]] = [build_checkpoints(r, req.departure, req.interval_mi) for r in routes]
    all_cps = [cp for cps in per_route_cps for cp in cps]
    latest_eta = max(cp.eta for cp in all_cps)
    series = weather.get_series((cp.coord for cp in all_cps), req.departure, latest_eta)

    route_payloads = []
    risks = []
    for idx, (route, cps) in enumerate(zip(routes, per_route_cps)):
        route_id = ROUTE_IDS[idx]
        spans = stretches(cps)
        cp_payloads = []
        stretch_levels = []
        worst = 0
        for cp, (start_mi, end_mi) in zip(cps, spans):
            sample = series[weather.cell_of(cp.coord)].at(cp.eta.timestamp())
            a = assess(sample.wind_mph, sample.rain_in_hr, sample.snow_in_hr, req.load_lb)
            worst = max(worst, a.level)
            stretch_levels.append((end_mi - start_mi, a.level))
            cp_payloads.append(
                {
                    "index": cp.index,
                    "mile": round(cp.mile, 1),
                    "lng": round(cp.coord[0], 5),
                    "lat": round(cp.coord[1], 5),
                    "eta": _iso(cp.eta),
                    "elapsed_s": round(cp.elapsed_s),
                    "weather": sample.to_dict(),
                    "risk": a.to_dict(),
                    "stretch": [round(start_mi, 2), round(end_mi, 2)],
                    "geometry": _round_coords(
                        simplify(slice_line(route.coords, route.cum_mi, start_mi, end_mi), DISPLAY_TOLERANCE_MI)
                    )
                    if end_mi > start_mi
                    else [],
                }
            )

        risk = summarize(route_id, route.duration_s, stretch_levels, worst)
        risks.append(risk)
        route_payloads.append(
            {
                "id": route_id,
                "summary": route.summary or f"Route {route_id}",
                "source": route.source,
                "distance_mi": round(route.distance_mi, 1),
                "duration_s": round(route.duration_s),
                "api_duration_s": round(route.api_duration_s),
                "arrival": _iso(req.departure + timedelta(seconds=route.duration_s)),
                "geometry": _round_coords(simplify(route.coords, DISPLAY_TOLERANCE_MI)),
                "checkpoints": cp_payloads,
                "risk": {
                    "miles_by_level": {LEVEL_NAMES[i]: round(m, 1) for i, m in enumerate(risk.miles_by_level)},
                    "avg_risk": round(risk.avg_risk, 2),
                    "worst_level": worst,
                    "worst_level_name": LEVEL_NAMES[worst],
                },
            }
        )

    rec = recommend(risks)
    corridor, spacing = corridor_points(routes)
    by_id = {r["id"]: r for r in route_payloads}
    for rank, rid in enumerate(rec.order, start=1):
        by_id[rid]["rank"] = rank

    return {
        "request": {
            "origin": list(req.origin),
            "destination": list(req.destination),
            "departure": _iso(req.departure),
            "load_lb": req.load_lb,
            "interval_mi": req.interval_mi,
        },
        "routes": route_payloads,
        "recommendation": {
            "route_id": rec.route_id,
            "order": rec.order,
            "reason": rec.reason,
            "warnings": rec.warnings,
        },
        "corridor": {"points": _round_coords(corridor), "spacing_mi": round(spacing, 1)},
    }


# --- Heatmap ------------------------------------------------------------------

MAX_CORRIDOR_POINTS = 150  # keeps a plan + heatmap well under Open-Meteo's 600 calls/min
HEATMAP_HOURS = 48


def corridor_points(routes: List[routing.Route]) -> Tuple[List[Coord], float]:
    """Sample points covering a band around all routes, de-duplicated on a grid.

    Points are placed along each route and to either side of it, so the heatmap
    shows weather the truck is driving *into*, not just on the line itself.
    """
    longest = max(r.cum_mi[-1] for r in routes)
    spacing = max(8.0, longest / 45)
    while True:
        offset = max(18.0, spacing * 1.2)
        grid = max(0.25, spacing / 69 * 0.8)  # never finer than the weather grid
        seen: Dict[tuple, Coord] = {}
        for r in routes:
            n = int(r.cum_mi[-1] // spacing) + 1
            for k in range(n + 1):
                d = min(k * spacing, r.cum_mi[-1])
                p = point_at(r.coords, r.cum_mi, d)
                ahead = point_at(r.coords, r.cum_mi, min(d + 1, r.cum_mi[-1]))
                behind = point_at(r.coords, r.cum_mi, max(d - 1, 0))
                heading = bearing_deg(behind, ahead)
                for c in (p, destination(p, heading + 90, offset), destination(p, heading - 90, offset)):
                    key = (round(c[0] / grid), round(c[1] / grid))
                    seen.setdefault(key, c)
        if len(seen) <= MAX_CORRIDOR_POINTS:
            return list(seen.values()), spacing
        spacing *= 1.3


def heatmap(points: List[Coord], start: datetime, load_lb: float, hours: int = HEATMAP_HOURS) -> dict:
    times = weather.hour_range(start, hours)
    end = datetime.fromtimestamp(times[-1], start.tzinfo)
    series = weather.get_series(points, start, end)

    scores: List[List[float]] = []
    for p in points:
        s = series[weather.cell_of(p)]
        row = []
        for ts in times:
            sample = s.at(ts)
            row.append(assess(sample.wind_mph, sample.rain_in_hr, sample.snow_in_hr, load_lb, explain=False).score)
        scores.append(row)
    return {
        "points": _round_coords(points),
        "times": [_iso(datetime.fromtimestamp(t, start.tzinfo)) for t in times],
        # scores[point][hour] in 0..4.99; the integer part is the risk level.
        "scores": scores,
    }

"""Per-route risk summaries and the recommendation.

Ranking follows the brief, in order:
    1. fewest Severe miles
    2. fewest High miles
    3. lowest average risk (distance-weighted level, 0-4)
    4. shortest travel time
No Travel miles are ranked before all of these: a route that crosses a No Travel
area is never preferred over one that does not.

Mileage figures are rounded to 0.1 mi and average risk to 0.01 before comparing,
so floating-point noise cannot decide a tie.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

from .risk import HIGH, LEVEL_NAMES, NO_TRAVEL, SEVERE


@dataclass
class RouteRisk:
    route_id: str
    duration_s: float
    distance_mi: float
    miles_by_level: List[float]  # index = level
    worst_level: int

    @property
    def avg_risk(self) -> float:
        total = sum(self.miles_by_level)
        if total <= 0:
            return 0.0
        return sum(level * miles for level, miles in enumerate(self.miles_by_level)) / total

    @property
    def no_travel_mi(self) -> float:
        return self.miles_by_level[NO_TRAVEL]

    @property
    def severe_mi(self) -> float:
        return self.miles_by_level[SEVERE]

    @property
    def high_mi(self) -> float:
        return self.miles_by_level[HIGH]

    def rank_key(self) -> Tuple[float, float, float, float, float]:
        return (
            round(self.no_travel_mi, 1),
            round(self.severe_mi, 1),
            round(self.high_mi, 1),
            round(self.avg_risk, 2),
            self.duration_s,
        )


def summarize(route_id: str, duration_s: float, stretch_levels: Sequence[Tuple[float, int]], worst: int) -> RouteRisk:
    """``stretch_levels`` is (miles, level) for each checkpoint's stretch of road."""
    miles = [0.0] * len(LEVEL_NAMES)
    for length, level in stretch_levels:
        miles[level] += length
    return RouteRisk(
        route_id=route_id,
        duration_s=duration_s,
        distance_mi=sum(miles),
        miles_by_level=miles,
        worst_level=worst,
    )


def _fmt_duration(seconds: float) -> str:
    minutes = int(round(abs(seconds) / 60))
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


@dataclass
class Recommendation:
    route_id: str
    order: List[str]
    reason: str
    warnings: List[str] = field(default_factory=list)


def recommend(risks: Sequence[RouteRisk]) -> Recommendation:
    ranked = sorted(risks, key=lambda r: r.rank_key())
    best = ranked[0]
    warnings: List[str] = []
    if best.no_travel_mi > 0:
        warnings.append(
            f"Every option crosses No Travel conditions. Route {best.route_id} has the least "
            f"({best.no_travel_mi:.0f} mi) - consider delaying departure."
        )
    elif best.severe_mi > 0:
        warnings.append(f"Route {best.route_id} still has {best.severe_mi:.0f} mi of Severe conditions.")

    if len(ranked) == 1:
        return Recommendation(best.route_id, [best.route_id], "Only one route was available.", warnings)

    # When the pick is not the fastest route, explain it against the fastest one:
    # that is the trade-off a driver actually cares about.
    fastest = min(risks, key=lambda r: r.duration_s)
    other = fastest if fastest.duration_s < best.duration_s - 60 else ranked[1]
    reason = _explain(best, other)
    return Recommendation(best.route_id, [r.route_id for r in ranked], reason, warnings)


def _explain(best: RouteRisk, runner: RouteRisk) -> str:
    b, r = best.rank_key(), runner.rank_key()
    time_diff = best.duration_s - runner.duration_s
    if time_diff > 60:
        cost = f", for {_fmt_duration(time_diff)} more driving"
    elif time_diff < -60:
        cost = f", and it is also {_fmt_duration(time_diff)} faster"
    else:
        cost = ""

    labels: Dict[int, str] = {0: "No Travel", 1: "Severe", 2: "High"}
    for i in range(3):
        if b[i] < r[i]:
            return (
                f"Route {best.route_id} has {b[i]:.0f} mi of {labels[i]} weather vs "
                f"{r[i]:.0f} mi on Route {runner.route_id}{cost}."
            )
    if b[3] < r[3]:
        return (
            f"Same Severe and High mileage as Route {runner.route_id}, but lower average risk "
            f"({b[3]:.2f} vs {r[3]:.2f}){cost}."
        )
    if time_diff < -60:
        return (
            f"Weather risk is the same on the top routes, so the fastest wins: Route {best.route_id} "
            f"saves {_fmt_duration(time_diff)} over Route {runner.route_id}."
        )
    return f"Weather risk and travel time are effectively equal; Route {best.route_id} is marginally better."

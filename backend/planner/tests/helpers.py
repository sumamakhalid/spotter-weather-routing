"""Test helpers: synthetic routes and forecasts, so tests never hit the network."""

from typing import Callable, List

from planner.services.geo import cumulative_distances
from planner.services.routing import Route
from planner.services.weather import Series


def straight_route(start=(-100.0, 40.0), miles=200.0, mph=50.0, points=201, summary="I-TEST") -> Route:
    """An eastbound route along a parallel, driven at constant speed."""
    # One degree of longitude at 40N is ~53 miles.
    deg = miles / 53.0
    coords = [(start[0] + deg * i / (points - 1), start[1]) for i in range(points)]
    cum = cumulative_distances(coords)
    segs = [(cum[i + 1] - cum[i]) / mph * 3600 for i in range(points - 1)]
    return Route(
        coords=coords,
        distance_mi=cum[-1],
        duration_s=sum(segs),
        api_duration_s=sum(segs),
        seg_durations=segs,
        summary=summary,
        source="api",
        cum_mi=cum,
    )


def series_from(fn: Callable[[int], dict], start_ts: int, hours: int) -> Series:
    """Build a Series where fn(hour_index) returns the variable values for that hour."""
    times = [start_ts + h * 3600 for h in range(hours + 1)]
    names = ["wind_speed_10m", "wind_gusts_10m", "rain", "showers", "snowfall", "temperature_2m", "weather_code"]
    values: dict = {n: [] for n in names}
    for h in range(hours + 1):
        row = fn(h)
        for n in names:
            values[n].append(row.get(n, 0.0))
    return Series(times, values)


def calm(_h: int) -> dict:
    return {"wind_speed_10m": 8.0, "temperature_2m": 50.0, "weather_code": 0}


def coords_of(route: Route) -> List:
    return route.coords

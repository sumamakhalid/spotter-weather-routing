"""Request validation, kept free of Django so it is easy to test."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, List, Optional

from .services.checkpoints import ALLOWED_INTERVALS
from .services.geo import Coord
from .services.planner import MAX_CORRIDOR_POINTS, TripRequest

MAX_LOAD_LB = 120_000
MAX_DEPARTURE_DAYS = 10
MAX_PAST_HOURS = 24


class ValidationError(ValueError):
    pass


def _coord(value: Any, name: str) -> Coord:
    try:
        lng, lat = float(value["lng"]), float(value["lat"])
    except (TypeError, KeyError, ValueError):
        raise ValidationError(f"{name} must be an object with numeric lng and lat.")
    if not (-180 <= lng <= 180 and -90 <= lat <= 90):
        raise ValidationError(f"{name} is outside valid coordinates.")
    return (lng, lat)


def parse_datetime(value: Any, name: str = "departure") -> datetime:
    if not isinstance(value, str):
        raise ValidationError(f"{name} must be an ISO 8601 string.")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValidationError(f"{name} is not a valid ISO 8601 date-time.")
    if dt.tzinfo is None:
        raise ValidationError(f"{name} must include a timezone offset (e.g. 2026-12-10T08:00:00Z).")
    return dt.astimezone(timezone.utc)


def _load(value: Any) -> float:
    try:
        load = float(value)
    except (TypeError, ValueError):
        raise ValidationError("load_lb must be a number.")
    if not 0 <= load <= MAX_LOAD_LB:
        raise ValidationError(f"load_lb must be between 0 and {MAX_LOAD_LB:,}.")
    return load


def trip_request(body: Any, now: Optional[datetime] = None) -> TripRequest:
    if not isinstance(body, dict):
        raise ValidationError("Request body must be a JSON object.")
    now = now or datetime.now(timezone.utc)
    departure = parse_datetime(body.get("departure"))
    if departure < now - timedelta(hours=MAX_PAST_HOURS):
        raise ValidationError("Departure is too far in the past.")
    if departure > now + timedelta(days=MAX_DEPARTURE_DAYS):
        raise ValidationError(f"Departure must be within {MAX_DEPARTURE_DAYS} days (forecast range).")

    try:
        interval = int(body.get("interval_mi", 25))
    except (TypeError, ValueError):
        raise ValidationError("interval_mi must be 10, 25 or 50.")
    if interval not in ALLOWED_INTERVALS:
        raise ValidationError("interval_mi must be 10, 25 or 50.")

    return TripRequest(
        origin=_coord(body.get("origin"), "origin"),
        destination=_coord(body.get("destination"), "destination"),
        departure=departure,
        load_lb=_load(body.get("load_lb")),
        interval_mi=interval,
    )


def heatmap_request(body: Any, now: Optional[datetime] = None):
    if not isinstance(body, dict):
        raise ValidationError("Request body must be a JSON object.")
    raw = body.get("points")
    if not isinstance(raw, list) or not raw:
        raise ValidationError("points must be a non-empty list of [lng, lat].")
    if len(raw) > MAX_CORRIDOR_POINTS:
        raise ValidationError(f"At most {MAX_CORRIDOR_POINTS} points are allowed.")
    points: List[Coord] = []
    for p in raw:
        try:
            lng, lat = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            raise ValidationError("Each point must be [lng, lat].")
        if not (-180 <= lng <= 180 and -90 <= lat <= 90):
            raise ValidationError("A point is outside valid coordinates.")
        points.append((lng, lat))
    now = now or datetime.now(timezone.utc)
    start = parse_datetime(body.get("start"), "start")
    if start > now + timedelta(days=MAX_DEPARTURE_DAYS):
        raise ValidationError(f"start must be within {MAX_DEPARTURE_DAYS} days.")
    return points, start, _load(body.get("load_lb"))

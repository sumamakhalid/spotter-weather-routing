"""Hourly forecasts from Open-Meteo, cached per ~7-mile grid cell.

Open-Meteo hourly conventions (timeformat=unixtime, timezone=GMT):
* wind_speed_10m / wind_gusts_10m are values *at* the hour.
* rain, showers and snowfall are totals for the *preceding* hour, i.e. a rate in
  in/hr for the hour ending at that timestamp.

So at an arrival time ``t`` we interpolate wind between the surrounding hours and
use the precipitation of the hour that contains ``t``.
"""

from __future__ import annotations

import threading
import time
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import config
from .geo import Coord
from .http import ProviderError, get_json

HOURLY_VARS = (
    "wind_speed_10m",
    "wind_gusts_10m",
    "rain",
    "showers",
    "snowfall",
    "temperature_2m",
    "weather_code",
)
# ~17 mi grid. Open-Meteo's free tier counts every location as one call
# (600/min, 10,000/day), so nearby checkpoints share a cell. Each checkpoint
# still reads the forecast at its own ETA.
CELL_DEG = 0.25
# Fetch at least this many hours from the start, so the 0-48 h heatmap can
# reuse the series fetched for the route plan instead of calling the API again.
MIN_WINDOW_HOURS = 50
CHUNK_SIZE = 50
MAX_WORKERS = 6
MAX_FORECAST_DAYS = 15

Cell = Tuple[float, float]


def cell_of(coord: Coord) -> Cell:
    """Snap a (lng, lat) point to the weather grid used for caching and de-duplication."""
    return (round(round(coord[0] / CELL_DEG) * CELL_DEG, 4), round(round(coord[1] / CELL_DEG) * CELL_DEG, 4))


@dataclass
class Sample:
    wind_mph: float
    gust_mph: Optional[float]
    rain_in_hr: float
    snow_in_hr: float
    temp_f: Optional[float]
    weather_code: Optional[int]

    def to_dict(self) -> dict:
        return {
            "wind_mph": round(self.wind_mph, 1),
            "gust_mph": None if self.gust_mph is None else round(self.gust_mph, 1),
            "rain_in_hr": round(self.rain_in_hr, 3),
            "snow_in_hr": round(self.snow_in_hr, 3),
            "temp_f": None if self.temp_f is None else round(self.temp_f),
            "weather_code": self.weather_code,
        }


class Series:
    """Hourly forecast for one grid cell."""

    def __init__(self, times: List[int], values: Dict[str, List[Optional[float]]]):
        self.times = times
        self.values = values

    def covers(self, start: int, end: int) -> bool:
        return bool(self.times) and self.times[0] <= start and self.times[-1] >= end

    def _get(self, name: str, i: int) -> Optional[float]:
        arr = self.values.get(name) or []
        return arr[i] if 0 <= i < len(arr) else None

    def at(self, ts: float) -> Sample:
        times = self.times
        if not times:
            raise ProviderError("Open-Meteo", "empty forecast")
        ts = min(max(ts, times[0]), times[-1])

        # Precipitation: the hour *ending* at or after ts.
        j = min(bisect_left(times, ts), len(times) - 1)
        # Wind/temperature: interpolate between the hours around ts.
        i = max(0, j - 1) if times[j] > ts else j
        span = times[j] - times[i]
        frac = 0.0 if span == 0 else (ts - times[i]) / span

        def interp(name: str) -> Optional[float]:
            a, b = self._get(name, i), self._get(name, j)
            if a is None or b is None:
                return a if b is None else b
            return a + (b - a) * frac

        rain = (self._get("rain", j) or 0.0) + (self._get("showers", j) or 0.0)
        code = self._get("weather_code", j)
        return Sample(
            wind_mph=interp("wind_speed_10m") or 0.0,
            gust_mph=interp("wind_gusts_10m"),
            rain_in_hr=rain,
            snow_in_hr=self._get("snowfall", j) or 0.0,
            temp_f=interp("temperature_2m"),
            weather_code=None if code is None else int(code),
        )


def _convert(values: List[Optional[float]], unit: str) -> List[Optional[float]]:
    """Normalise to mph / inches regardless of what units the API returned."""
    factor = {"km/h": 0.621371, "m/s": 2.236936, "kn": 1.150779, "cm": 1 / 2.54, "mm": 1 / 25.4}.get(unit, 1.0)
    if factor == 1.0:
        return values
    return [None if v is None else v * factor for v in values]


def _parse_location(raw: dict) -> Series:
    hourly = raw.get("hourly") or {}
    units = raw.get("hourly_units") or {}
    times = [int(t) for t in hourly.get("time", [])]
    values = {name: _convert(list(hourly.get(name) or []), units.get(name, "")) for name in HOURLY_VARS}
    return Series(times, values)


class _Cache:
    def __init__(self):
        self._data: Dict[Cell, Tuple[float, Series]] = {}
        self._lock = threading.Lock()

    def get(self, cell: Cell, start: int, end: int) -> Optional[Series]:
        with self._lock:
            hit = self._data.get(cell)
        if not hit:
            return None
        stored_at, series = hit
        if time.time() - stored_at > config.WEATHER_CACHE_SECONDS or not series.covers(start, end):
            return None
        return series

    def put(self, cell: Cell, series: Series) -> None:
        with self._lock:
            if len(self._data) > 20_000:
                self._data.clear()
            self._data[cell] = (time.time(), series)


_cache = _Cache()


def _fetch_chunk(cells: Sequence[Cell], start_date: str, end_date: str) -> Dict[Cell, Series]:
    params = {
        "latitude": ",".join(f"{c[1]:.4f}" for c in cells),
        "longitude": ",".join(f"{c[0]:.4f}" for c in cells),
        "hourly": ",".join(HOURLY_VARS),
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "temperature_unit": "fahrenheit",
        "timeformat": "unixtime",
        "timezone": "GMT",
        "start_date": start_date,
        "end_date": end_date,
    }
    url = config.OPEN_METEO_URL
    if config.OPEN_METEO_API_KEY:
        params["apikey"] = config.OPEN_METEO_API_KEY
        url = url.replace("://api.", "://customer-api.")
    data = get_json(url, params, provider="Open-Meteo", timeout=25)
    if isinstance(data, dict) and data.get("error"):
        raise ProviderError("Open-Meteo", data.get("reason", "unknown error"))
    rows = data if isinstance(data, list) else [data]
    if len(rows) != len(cells):
        raise ProviderError("Open-Meteo", f"expected {len(cells)} locations, got {len(rows)}")
    return {cell: _parse_location(row) for cell, row in zip(cells, rows)}


def _hour_floor(ts: float) -> int:
    return int(ts // 3600 * 3600)


def check_window(end: datetime) -> None:
    now = datetime.now(timezone.utc)
    if end > now + timedelta(days=MAX_FORECAST_DAYS):
        raise ValueError(
            f"Forecasts only reach {MAX_FORECAST_DAYS} days ahead; this trip would end {end:%Y-%m-%d %H:%M} UTC."
        )


def get_series(coords: Iterable[Coord], start: datetime, end: datetime) -> Dict[Cell, Series]:
    """Forecast series covering [start, end] for every grid cell touched by ``coords``."""
    check_window(end)
    fetch_end = max(end, start + timedelta(hours=MIN_WINDOW_HOURS))
    start_ts = _hour_floor(start.timestamp())
    end_ts = _hour_floor(end.timestamp()) + 3600

    cells = list(dict.fromkeys(cell_of(c) for c in coords))
    result: Dict[Cell, Series] = {}
    missing: List[Cell] = []
    for cell in cells:
        hit = _cache.get(cell, start_ts, end_ts)
        if hit is not None:
            result[cell] = hit
        else:
            missing.append(cell)

    if missing:
        # Pad a day each side so cached series can serve nearby requests.
        start_date = (datetime.fromtimestamp(start_ts, timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%d")
        end_date = (fetch_end + timedelta(hours=1)).astimezone(timezone.utc).strftime("%Y-%m-%d")
        chunks = [missing[i : i + CHUNK_SIZE] for i in range(0, len(missing), CHUNK_SIZE)]
        workers = max(1, min(MAX_WORKERS, len(chunks)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for fetched in pool.map(lambda ch: _fetch_chunk(ch, start_date, end_date), chunks):
                for cell, series in fetched.items():
                    _cache.put(cell, series)
                    result[cell] = series
    return result


def hour_range(start: datetime, hours: int) -> List[int]:
    """Unix timestamps for ``hours + 1`` whole hours starting at the hour of ``start``."""
    base = _hour_floor(start.timestamp())
    return [base + h * 3600 for h in range(hours + 1)]


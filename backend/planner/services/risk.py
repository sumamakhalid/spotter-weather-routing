"""Weather risk classification, following the assessment's threshold and load rules.

Levels are integers so they can be compared and averaged:
    0 Low, 1 Moderate, 2 High, 3 Severe, 4 No Travel

Band edges in the brief overlap (e.g. rain "0.10-0.25" and "0.25-0.50"). We treat
each band as lower-inclusive, so a value sitting exactly on an edge goes to the
worse level - the conservative choice for a safety tool. The "No Travel" rain and
snow bands are written as strict ">", so exactly 1.00 in/hr rain or 3.0 in/hr snow
stays Severe, as written.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = range(5)
LEVEL_NAMES = ["Low", "Moderate", "High", "Severe", "No Travel"]

# Wind (mph): <25 Low, 25-34 Moderate, 35-44 High, 45-54 Severe, >=55 No Travel
WIND_EDGES = (25.0, 35.0, 45.0, 55.0)
# Rain (in/hr): <0.10 Low, 0.10-0.25 Moderate, 0.25-0.50 High, 0.50-1.00 Severe, >1.00 No Travel
RAIN_EDGES = (0.10, 0.25, 0.50, 1.00)
# Snow (in/hr): <0.5 Low, 0.5-1.0 Moderate, 1.0-2.0 High, 2.0-3.0 Severe, >3.0 No Travel
SNOW_EDGES = (0.5, 1.0, 2.0, 3.0)

# Load rules
HEAVY_SEVERE_WIND_LB = 30_000  # 45-54 mph + >30,000 lb -> No Travel
HEAVY_HIGH_WIND_LB = 40_000  # 35-44 mph + >40,000 lb -> Severe


def wind_level(mph: float) -> int:
    """Wind bands are lower-inclusive all the way up (>=55 is No Travel)."""
    for level, edge in enumerate(WIND_EDGES):
        if mph < edge:
            return level
    return NO_TRAVEL


def _precip_level(value: float, edges) -> int:
    moderate, high, severe, no_travel = edges
    if value > no_travel:
        return NO_TRAVEL
    if value >= severe:
        return SEVERE
    if value >= high:
        return HIGH
    if value >= moderate:
        return MODERATE
    return LOW


def rain_level(in_per_hr: float) -> int:
    return _precip_level(in_per_hr, RAIN_EDGES)


def snow_level(in_per_hr: float) -> int:
    return _precip_level(in_per_hr, SNOW_EDGES)


def wind_level_with_load(mph: float, load_lb: float) -> int:
    level = wind_level(mph)
    if level == SEVERE and load_lb > HEAVY_SEVERE_WIND_LB:
        return NO_TRAVEL
    if level == HIGH and load_lb > HEAVY_HIGH_WIND_LB:
        return SEVERE
    return level


def _band_score(value: float, edges, inclusive_top: bool) -> float:
    """Continuous 0..4.99 score: integer part is the band, fraction is position in it.

    Used only for the heatmap so colour changes smoothly inside a band.
    """
    stops = (0.0, *edges)
    for i in range(len(stops) - 1):
        lo, hi = stops[i], stops[i + 1]
        in_band = value < hi or (inclusive_top and i == len(stops) - 2 and value <= hi)
        if in_band:
            return i + max(0.0, min(0.99, (value - lo) / (hi - lo)))
    top = edges[-1]
    return 4 + min(0.99, (value - top) / top)


@dataclass
class Assessment:
    level: int
    wind_level: int
    rain_level: int
    snow_level: int
    load_adjusted: bool
    score: float  # continuous version of ``level`` for the heatmap
    reasons: List[str] = field(default_factory=list)

    @property
    def level_name(self) -> str:
        return LEVEL_NAMES[self.level]

    def to_dict(self) -> dict:
        return {
            "level": self.level,
            "level_name": self.level_name,
            "factors": {"wind": self.wind_level, "rain": self.rain_level, "snow": self.snow_level},
            "load_adjusted": self.load_adjusted,
            "reasons": self.reasons,
        }


def assess(
    wind_mph: Optional[float],
    rain_in_hr: Optional[float],
    snow_in_hr: Optional[float],
    load_lb: float,
    explain: bool = True,
) -> Assessment:
    """Classify one point in time. Missing values are treated as calm/dry."""
    wind = wind_mph or 0.0
    rain = rain_in_hr or 0.0
    snow = snow_in_hr or 0.0

    base_wind = wind_level(wind)
    wl = wind_level_with_load(wind, load_lb)
    rl = rain_level(rain)
    sl = snow_level(snow)
    level = max(wl, rl, sl)

    score = max(
        _band_score(wind, WIND_EDGES, inclusive_top=False),
        _band_score(rain, RAIN_EDGES, inclusive_top=True),
        _band_score(snow, SNOW_EDGES, inclusive_top=True),
    )
    # Keep the continuous score inside the (load-adjusted) level's band.
    score = min(max(score, float(level)), level + 0.99)

    reasons: List[str] = []
    if explain and level > LOW:
        if wl == level:
            if wl != base_wind:
                reasons.append(
                    f"Wind {wind:.0f} mph with {load_lb:,.0f} lb load → {LEVEL_NAMES[wl]}"
                    f" (would be {LEVEL_NAMES[base_wind]} unloaded)"
                )
            else:
                reasons.append(f"Wind {wind:.0f} mph → {LEVEL_NAMES[wl]}")
        if rl == level:
            reasons.append(f"Rain {rain:.2f} in/hr → {LEVEL_NAMES[rl]}")
        if sl == level:
            reasons.append(f"Snow {snow:.2f} in/hr → {LEVEL_NAMES[sl]}")

    return Assessment(
        level=level,
        wind_level=wl,
        rain_level=rl,
        snow_level=sl,
        load_adjusted=wl != base_wind,
        score=round(score, 2),
        reasons=reasons,
    )

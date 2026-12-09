"""Runtime configuration for the planning services, read from environment variables."""

from __future__ import annotations

import os


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


# Routing: Mapbox is used when a token is set, otherwise the public OSRM server.
MAPBOX_TOKEN = os.environ.get("MAPBOX_TOKEN", "").strip()
OSRM_URL = os.environ.get("OSRM_URL", "https://router.project-osrm.org").rstrip("/")

# Weather
OPEN_METEO_URL = os.environ.get("OPEN_METEO_URL", "https://api.open-meteo.com/v1/forecast")
OPEN_METEO_API_KEY = os.environ.get("OPEN_METEO_API_KEY", "").strip()
WEATHER_CACHE_SECONDS = int(_float("WEATHER_CACHE_SECONDS", 1800))

# Geocoding: Mapbox when a token is set, otherwise Photon (OpenStreetMap data).
PHOTON_URL = os.environ.get("PHOTON_URL", "https://photon.komoot.io/api").rstrip("/")

# Routing APIs return car travel times. Trucks are governed/limited to lower
# speeds, so no stretch of road is assumed faster than this.
TRUCK_MAX_MPH = _float("TRUCK_MAX_MPH", 65.0)

ROUTE_OPTIONS = 3

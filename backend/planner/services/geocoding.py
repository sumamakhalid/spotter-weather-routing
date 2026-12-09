"""Place search for the origin/destination inputs (Mapbox when configured, else Photon)."""

from __future__ import annotations

import urllib.parse
from typing import List

from . import config
from .http import get_json


def _photon(query: str, limit: int) -> List[dict]:
    data = get_json(
        f"{config.PHOTON_URL}/",
        {"q": query, "limit": limit * 2, "lang": "en"},
        provider="Photon",
        timeout=8,
        retries=1,
    )
    out = []
    for f in data.get("features", []):
        props = f.get("properties", {})
        lng, lat = f["geometry"]["coordinates"]
        name = props.get("name") or props.get("street") or ""
        parts = [name, props.get("city") if props.get("city") != name else None, props.get("state"), props.get("country")]
        label = ", ".join(p for p in parts if p)
        if label and all(o["label"] != label for o in out):
            out.append({"label": label, "lng": lng, "lat": lat})
    return out[:limit]


def _mapbox(query: str, limit: int) -> List[dict]:
    url = f"https://api.mapbox.com/geocoding/v5/mapbox.places/{urllib.parse.quote(query)}.json"
    data = get_json(
        url,
        {"access_token": config.MAPBOX_TOKEN, "limit": limit, "types": "place,locality,address,poi,postcode,region"},
        provider="Mapbox Geocoding",
        timeout=8,
        retries=1,
    )
    return [
        {"label": f["place_name"], "lng": f["center"][0], "lat": f["center"][1]} for f in data.get("features", [])
    ]


def search(query: str, limit: int = 5) -> List[dict]:
    query = query.strip()
    if len(query) < 2:
        return []
    return _mapbox(query, limit) if config.MAPBOX_TOKEN else _photon(query, limit)

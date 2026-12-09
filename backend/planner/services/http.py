"""Tiny JSON-over-HTTP helper on the standard library (keeps the core dependency-free)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Mapping, Optional

USER_AGENT = "spotter-weather-routing/1.0 (assessment project)"


class ProviderError(Exception):
    """A third-party API failed or returned something unusable."""

    def __init__(self, provider: str, message: str, status: Optional[int] = None):
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.status = status


def get_json(
    url: str,
    params: Optional[Mapping[str, Any]] = None,
    *,
    provider: str,
    timeout: float = 15.0,
    retries: int = 2,
) -> Any:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params, safe=',;')}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})

    last_error: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:300]
            last_error = ProviderError(provider, f"HTTP {exc.code}: {body}", exc.code)
            # Retry only on rate limits and server errors.
            if exc.code not in (429, 500, 502, 503, 504):
                raise last_error from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = ProviderError(provider, str(exc))
        if attempt < retries:
            time.sleep(0.6 * (attempt + 1))
    assert last_error is not None
    raise last_error

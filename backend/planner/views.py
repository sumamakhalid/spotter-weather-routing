"""HTTP layer: parse, validate, call the planning services, return JSON."""

from __future__ import annotations

import json
import logging

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import validation
from .services import geocoding, planner
from .services.http import ProviderError

log = logging.getLogger(__name__)


def _body(request: HttpRequest):
    try:
        return json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        raise validation.ValidationError("Body is not valid JSON.")


def _error(message: str, status: int) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


def _handle(fn):
    """Map domain errors to HTTP status codes in one place."""

    def wrapper(request, *args, **kwargs):
        try:
            return fn(request, *args, **kwargs)
        except validation.ValidationError as exc:
            return _error(str(exc), 400)
        except ValueError as exc:  # e.g. forecast window, origin == destination
            return _error(str(exc), 422)
        except ProviderError as exc:
            log.warning("Provider failure: %s", exc)
            if exc.status == 429:
                return _error(
                    f"{exc.provider} is rate-limiting requests (free tier). Please wait a minute and try again.", 503
                )
            return _error(f"Upstream service problem ({exc.provider}). Please try again.", 502)

    wrapper.__name__ = fn.__name__
    return wrapper


@require_GET
def health(request):
    return JsonResponse({"ok": True})


@require_GET
@_handle
def geocode(request):
    q = request.GET.get("q", "")
    return JsonResponse({"results": geocoding.search(q)})


@csrf_exempt
@require_POST
@_handle
def plan(request):
    req = validation.trip_request(_body(request))
    return JsonResponse(planner.plan_trip(req))


@csrf_exempt
@require_POST
@_handle
def heatmap(request):
    points, start, load = validation.heatmap_request(_body(request))
    return JsonResponse(planner.heatmap(points, start, load))

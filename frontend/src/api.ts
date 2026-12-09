import type { HeatmapResponse, LngLat, Place, PlanResponse } from "./types";

const BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError("Can't reach the server. Is the backend running?");
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(body.error ?? `Request failed (${res.status})`);
  return body as T;
}

export function searchPlaces(q: string, signal?: AbortSignal): Promise<Place[]> {
  return request<{ results: Place[] }>(`/api/geocode?q=${encodeURIComponent(q)}`, { signal }).then(
    (r) => r.results,
  );
}

export interface PlanInput {
  origin: Place;
  destination: Place;
  departure: string; // ISO with offset
  load_lb: number;
  interval_mi: number;
}

export function planTrip(input: PlanInput): Promise<PlanResponse> {
  return request<PlanResponse>("/api/plan", {
    method: "POST",
    body: JSON.stringify({
      ...input,
      origin: { lng: input.origin.lng, lat: input.origin.lat },
      destination: { lng: input.destination.lng, lat: input.destination.lat },
    }),
  });
}

export function fetchHeatmap(points: LngLat[], start: string, loadLb: number): Promise<HeatmapResponse> {
  return request<HeatmapResponse>("/api/heatmap", {
    method: "POST",
    body: JSON.stringify({ points, start, load_lb: loadLb }),
  });
}

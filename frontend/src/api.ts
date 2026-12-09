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

// Place search goes straight from the browser to Open-Meteo's geocoder: it is
// built for city names, answers in ~100 ms and skips a hop through our server.
// Our own /api/geocode (Photon, full addresses) is the fallback.
const GEOCODER = "https://geocoding-api.open-meteo.com/v1/search";
const placeCache = new Map<string, Place[]>();

interface OpenMeteoPlace {
  name: string;
  latitude: number;
  longitude: number;
  admin1?: string;
  country?: string;
  country_code?: string;
}

async function openMeteoSearch(q: string, signal?: AbortSignal): Promise<Place[]> {
  // The geocoder matches names only, so "Kansas City, Missouri" is searched as
  // "Kansas City" and the part after the comma narrows the results.
  const [name, ...rest] = q.split(",").map((s) => s.trim());
  const hint = rest.join(" ").toLowerCase();
  const url = `${GEOCODER}?name=${encodeURIComponent(name)}&count=10&language=en&format=json`;
  const res = await fetch(url, { signal });
  if (!res.ok) throw new Error(`geocoder ${res.status}`);
  const data: { results?: OpenMeteoPlace[] } = await res.json();
  const places = (data.results ?? []).map((r) => ({
    label: [r.name, r.admin1, r.country].filter(Boolean).join(", "),
    lng: r.longitude,
    lat: r.latitude,
  }));
  const narrowed = hint ? places.filter((p) => p.label.toLowerCase().includes(hint)) : places;
  return (narrowed.length ? narrowed : places).slice(0, 6);
}

export async function searchPlaces(q: string, signal?: AbortSignal): Promise<Place[]> {
  const key = q.trim().toLowerCase();
  const cached = placeCache.get(key);
  if (cached) return cached;
  let results: Place[] = [];
  try {
    results = await openMeteoSearch(q, signal);
  } catch (e) {
    if (signal?.aborted) throw e;
  }
  if (!results.length) {
    // Addresses and places the city geocoder doesn't know.
    results = await request<{ results: Place[] }>(`/api/geocode?q=${encodeURIComponent(q)}`, { signal }).then(
      (r) => r.results,
    );
  }
  placeCache.set(key, results);
  return results;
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

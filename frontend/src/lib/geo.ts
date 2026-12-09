import type { LngLat, RouteOption } from "../types";

const R_MI = 3958.7613;
const rad = (d: number) => (d * Math.PI) / 180;

export function haversineMi(a: LngLat, b: LngLat): number {
  const dLat = rad(b[1] - a[1]);
  const dLng = rad(b[0] - a[0]);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a[1])) * Math.cos(rad(b[1])) * Math.sin(dLng / 2) ** 2;
  return 2 * R_MI * Math.asin(Math.min(1, Math.sqrt(h)));
}

export function cumulative(coords: LngLat[]): number[] {
  const out = [0];
  for (let i = 1; i < coords.length; i++) out.push(out[i - 1] + haversineMi(coords[i - 1], coords[i]));
  return out;
}

export function pointAt(coords: LngLat[], cum: number[], d: number): LngLat {
  if (d <= 0) return coords[0];
  if (d >= cum[cum.length - 1]) return coords[coords.length - 1];
  let lo = 0;
  let hi = cum.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (cum[mid] <= d) lo = mid;
    else hi = mid;
  }
  const t = (d - cum[lo]) / (cum[hi] - cum[lo] || 1);
  const [a, b] = [coords[lo], coords[hi]];
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
}

/** Where the truck is `elapsedS` seconds after departure, using checkpoint ETAs. */
export function truckPosition(route: RouteOption, cum: number[], elapsedS: number): LngLat {
  const cps = route.checkpoints;
  let mile: number;
  if (elapsedS <= 0) mile = 0;
  else if (elapsedS >= cps[cps.length - 1].elapsed_s) mile = route.distance_mi;
  else {
    const i = cps.findIndex((c) => c.elapsed_s > elapsedS);
    const a = cps[i - 1];
    const b = cps[i];
    mile = a.mile + ((b.mile - a.mile) * (elapsedS - a.elapsed_s)) / (b.elapsed_s - a.elapsed_s || 1);
  }
  // Geometry is simplified, so scale reported miles onto its own length.
  const scale = cum[cum.length - 1] / (route.distance_mi || 1);
  return pointAt(route.geometry, cum, mile * scale);
}

export function bounds(lines: LngLat[][]): [LngLat, LngLat] {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const line of lines)
    for (const [x, y] of line) {
      if (x < minX) minX = x;
      if (y < minY) minY = y;
      if (x > maxX) maxX = x;
      if (y > maxY) maxY = y;
    }
  return [[minX, minY], [maxX, maxY]];
}

/**
 * Where to put a route's label: the point along its middle stretch that is
 * farthest from the other routes, so labels sit where routes diverge.
 */
export function labelPoint(route: RouteOption, all: RouteOption[]): LngLat {
  const cum = cumulative(route.geometry);
  const total = cum[cum.length - 1];
  const others = all
    .filter((r) => r.id !== route.id)
    .map((r) => {
      const step = Math.max(1, Math.floor(r.geometry.length / 300));
      return r.geometry.filter((_, i) => i % step === 0);
    });
  let best = pointAt(route.geometry, cum, total / 2);
  let bestDist = -1;
  for (let k = 0; k <= 12; k++) {
    const p = pointAt(route.geometry, cum, total * (0.2 + (0.6 * k) / 12));
    let nearest = Infinity;
    for (const line of others) for (const q of line) nearest = Math.min(nearest, haversineMi(p, q));
    if (nearest > bestDist) {
      bestDist = nearest;
      best = p;
    }
  }
  return best;
}

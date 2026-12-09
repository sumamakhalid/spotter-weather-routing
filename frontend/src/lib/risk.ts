import type { LevelName } from "../types";

export const LEVELS: LevelName[] = ["Low", "Moderate", "High", "Severe", "No Travel"];

export const LEVEL_COLORS = ["#16a34a", "#ca8a04", "#ea580c", "#dc2626", "#7e22ce"];

export const levelColor = (level: number) => LEVEL_COLORS[Math.max(0, Math.min(4, level))];

/** MapLibre expression mapping a numeric `level` property to its colour. */
export const levelColorExpr = [
  "match",
  ["get", "level"],
  0, LEVEL_COLORS[0],
  1, LEVEL_COLORS[1],
  2, LEVEL_COLORS[2],
  3, LEVEL_COLORS[3],
  4, LEVEL_COLORS[4],
  "#64748b",
];

const WMO: Array<[number[], string]> = [
  [[0], "Clear"],
  [[1, 2], "Partly cloudy"],
  [[3], "Overcast"],
  [[45, 48], "Fog"],
  [[51, 53, 55, 56, 57], "Drizzle"],
  [[61, 63, 65], "Rain"],
  [[66, 67], "Freezing rain"],
  [[71, 73, 75, 77], "Snow"],
  [[80, 81, 82], "Rain showers"],
  [[85, 86], "Snow showers"],
  [[95, 96, 99], "Thunderstorm"],
];

export function describeWeather(code: number | null): string {
  if (code == null) return "—";
  return WMO.find(([codes]) => codes.includes(code))?.[1] ?? "—";
}

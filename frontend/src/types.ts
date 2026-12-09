export type LngLat = [number, number];

export interface Place {
  label: string;
  lng: number;
  lat: number;
}

export type LevelName = "Low" | "Moderate" | "High" | "Severe" | "No Travel";

export interface Weather {
  wind_mph: number;
  gust_mph: number | null;
  rain_in_hr: number;
  snow_in_hr: number;
  temp_f: number | null;
  weather_code: number | null;
}

export interface Risk {
  level: number;
  level_name: LevelName;
  factors: { wind: number; rain: number; snow: number };
  load_adjusted: boolean;
  reasons: string[];
}

export interface Checkpoint {
  index: number;
  mile: number;
  lng: number;
  lat: number;
  eta: string;
  elapsed_s: number;
  weather: Weather;
  risk: Risk;
  stretch: [number, number];
  geometry: LngLat[];
}

export interface RouteOption {
  id: string;
  rank: number;
  summary: string;
  source: "api" | "via";
  distance_mi: number;
  duration_s: number;
  api_duration_s: number;
  arrival: string;
  geometry: LngLat[];
  checkpoints: Checkpoint[];
  risk: {
    miles_by_level: Record<LevelName, number>;
    avg_risk: number;
    worst_level: number;
    worst_level_name: LevelName;
  };
}

export interface PlanResponse {
  request: {
    origin: LngLat;
    destination: LngLat;
    departure: string;
    load_lb: number;
    interval_mi: number;
  };
  routes: RouteOption[];
  recommendation: {
    route_id: string;
    order: string[];
    reason: string;
    warnings: string[];
  };
  corridor: { points: LngLat[]; spacing_mi: number };
}

export interface HeatmapResponse {
  points: LngLat[];
  times: string[];
  /** scores[point][hour], 0..4.99 — the integer part is the risk level. */
  scores: number[][];
}

export interface TripForm {
  origin: Place | null;
  destination: Place | null;
  departureLocal: string; // value of <input type="datetime-local">
  loadLb: number;
  intervalMi: 10 | 25 | 50;
}

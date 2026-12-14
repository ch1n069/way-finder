// Mirrors the backend's JSON (backend/planner/api.py). Keep the two in step.

export interface LatLon {
  lat: number;
  lon: number;
}

export interface Place extends LatLon {
  label: string;
}

/** Index into `TripPlan.risk_levels`: 0 Low … 4 No Travel. */
export type RiskLevel = 0 | 1 | 2 | 3 | 4;

export const INTERVALS_MILES = [10, 25, 50] as const;
export type IntervalMiles = (typeof INTERVALS_MILES)[number];

export interface TripRequest {
  origin: LatLon;
  destination: LatLon;
  /** ISO 8601 with a time zone offset. */
  departure: string;
  load_lb: number;
  interval_miles: IntervalMiles;
}

export interface Weather {
  wind_mph: number;
  rain_in_hr: number;
  snow_in_hr: number;
}

export interface Checkpoint {
  mile: number;
  lat: number;
  lon: number;
  /** UTC ISO 8601. */
  eta: string;
  covers_miles: number;
  /** null when the forecast had no data for this point and hour. */
  weather: Weather | null;
  risk: RiskLevel | null;
}

export interface Route {
  id: string;
  length_miles: number;
  duration_s: number;
  /** Miles at each risk level, indexed by RiskLevel. */
  miles_by_level: number[];
  average_risk: number;
  no_data_miles: number;
  path: [lat: number, lon: number][];
  checkpoints: Checkpoint[];
}

export interface HeatmapCell {
  south: number;
  west: number;
  north: number;
  east: number;
  /** One entry per hour from `Heatmap.start`. */
  risk: (RiskLevel | null)[];
}

export interface Heatmap {
  start: string;
  hours: number;
  cells: HeatmapCell[];
}

export interface Recommendation {
  route_id: string;
  reason: string;
  warning: string | null;
}

export interface TripPlan {
  risk_levels: string[];
  routes: Route[];
  /** Route ids, best first. */
  ranking: string[];
  recommendation: Recommendation;
  heatmap: Heatmap;
  warnings: string[];
}

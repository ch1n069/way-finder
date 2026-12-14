import type { Place, TripPlan, TripRequest } from "./types";

// Set at build time (Vite inlines it): .env.development locally, a Docker build arg in production.
export const API_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

/** A failed request. `fieldErrors` holds the backend's per-field messages from a 400. */
export class ApiError extends Error {
  readonly status: number;
  readonly fieldErrors: Record<string, string>;

  constructor(message: string, status: number, fieldErrors: Record<string, string> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.fieldErrors = fieldErrors;
  }
}

interface ErrorBody {
  error?: string;
  errors?: Record<string, string>;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch (error) {
    if (init.signal?.aborted) throw error;
    throw new ApiError("Cannot reach the server. Check your connection and try again.", 0);
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const { error, errors } = (body ?? {}) as ErrorBody;
    const message = error ?? (errors ? "Please fix the highlighted fields." : `Request failed (HTTP ${response.status}).`);
    throw new ApiError(message, response.status, errors);
  }
  return body as T;
}

export function planTrip(trip: TripRequest, signal?: AbortSignal): Promise<TripPlan> {
  return request<TripPlan>("/api/trips/plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(trip),
    signal,
  });
}

export async function searchPlaces(query: string, signal?: AbortSignal): Promise<Place[]> {
  const { places } = await request<{ places: Place[] }>(`/api/geocode?q=${encodeURIComponent(query)}`, { signal });
  return places;
}

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type ApiError, planTrip, searchPlaces } from "./client";
import type { TripRequest } from "./types";

// The client throws only ApiError (aborts are handled by TanStack Query itself).
declare module "@tanstack/react-query" {
  interface Register {
    defaultError: ApiError;
  }
}

// Forecasts change hourly; the backend caches weather for 30 minutes, so match it.
const PLAN_STALE_MS = 30 * 60 * 1000;
const PLACES_STALE_MS = 24 * 60 * 60 * 1000;
export const MIN_SEARCH_LENGTH = 3;

/** The plan for the submitted trip. Keyed by the request, so a changed input cancels the old call. */
export function useTripPlan(trip: TripRequest | null) {
  return useQuery({
    queryKey: ["plan", trip],
    queryFn: ({ signal }) => planTrip(trip!, signal),
    enabled: trip !== null,
    staleTime: PLAN_STALE_MS,
    // Keep the last plan on screen while the next one loads.
    placeholderData: keepPreviousData,
  });
}

/** Place suggestions for already-debounced search text. */
export function usePlaceSearch(query: string) {
  return useQuery({
    queryKey: ["places", query],
    queryFn: ({ signal }) => searchPlaces(query, signal),
    enabled: query.length >= MIN_SEARCH_LENGTH,
    staleTime: PLACES_STALE_MS,
  });
}

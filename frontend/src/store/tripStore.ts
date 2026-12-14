import { create } from "zustand";
import type { TripRequest } from "../api/types";

/** UI state shared across the sidebar and the map. Server data lives in TanStack Query. */
interface TripState {
  /** The last submitted trip; drives the plan query. */
  trip: TripRequest | null;
  /** The route the map is zoomed to; null means all routes. */
  focusedRouteId: string | null;
  /** Hours after the heatmap start, 0–48. */
  heatmapHour: number;
  heatmapVisible: boolean;
  submitTrip: (trip: TripRequest) => void;
  focusRoute: (id: string | null) => void;
  setHeatmapHour: (hour: number) => void;
  setHeatmapVisible: (visible: boolean) => void;
}

export const useTripStore = create<TripState>()((set) => ({
  trip: null,
  focusedRouteId: null,
  heatmapHour: 0,
  heatmapVisible: true,
  submitTrip: (trip) => set({ trip, focusedRouteId: null, heatmapHour: 0 }),
  focusRoute: (focusedRouteId) => set({ focusedRouteId }),
  setHeatmapHour: (heatmapHour) => set({ heatmapHour }),
  setHeatmapVisible: (heatmapVisible) => set({ heatmapVisible }),
}));

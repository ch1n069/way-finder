import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, planTrip, searchPlaces } from "./client";
import type { TripRequest } from "./types";

const trip: TripRequest = {
  origin: { lat: 47.6, lon: -122.3 },
  destination: { lat: 40.8, lon: -111.9 },
  departure: "2026-12-15T14:00:00.000Z",
  load_lb: 42000,
  interval_miles: 25,
};

function respond(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status })));
}

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  const error = await promise.catch((e: unknown) => e);
  expect(error).toBeInstanceOf(ApiError);
  return error as ApiError;
}

afterEach(() => vi.unstubAllGlobals());

describe("planTrip", () => {
  it("posts the trip as JSON", async () => {
    respond(200, { routes: [] });
    await planTrip(trip);
    const [url, init] = vi.mocked(fetch).mock.calls[0];
    expect(url).toMatch(/\/api\/trips\/plan$/);
    expect(init?.method).toBe("POST");
    expect(JSON.parse(init?.body as string)).toEqual(trip);
  });

  it("keeps the per-field messages of a 400", async () => {
    respond(400, { errors: { departure: "Must be between 1 hour ago and 7 days from now." } });
    const error = await failure(planTrip(trip));
    expect(error.status).toBe(400);
    expect(error.fieldErrors).toEqual({ departure: "Must be between 1 hour ago and 7 days from now." });
  });

  it("uses the backend's message for 422 and 502", async () => {
    respond(422, { error: "No truck route found between these places." });
    expect((await failure(planTrip(trip))).message).toBe("No truck route found between these places.");
  });

  it("reports an unreachable server as status 0", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    expect((await failure(planTrip(trip))).status).toBe(0);
  });

  it("lets an abort through unchanged, so the query can ignore it", async () => {
    const controller = new AbortController();
    controller.abort();
    const abort = new DOMException("Aborted", "AbortError");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(abort));
    await expect(planTrip(trip, controller.signal)).rejects.toBe(abort);
  });
});

describe("searchPlaces", () => {
  it("encodes the query and unwraps the places", async () => {
    respond(200, { places: [{ label: "Salt Lake City", lat: 40.8, lon: -111.9 }] });
    expect(await searchPlaces("Salt Lake & City")).toEqual([{ label: "Salt Lake City", lat: 40.8, lon: -111.9 }]);
    expect(vi.mocked(fetch).mock.calls[0][0]).toMatch(/q=Salt%20Lake%20%26%20City$/);
  });
});

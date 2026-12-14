import { describe, expect, it } from "vitest";
import type { Route } from "../api/types";
import { addHours, formatDuration, localInputToIso, nextHour, routeSummary, toLocalInputValue } from "./format";

describe("formatDuration", () => {
  it("shows hours and zero-padded minutes", () => {
    expect(formatDuration(47557)).toBe("13h 13m");
    expect(formatDuration(3600 + 5 * 60)).toBe("1h 05m");
  });

  it("rounds to the nearest minute, carrying into the hour", () => {
    expect(formatDuration(3599)).toBe("1h 00m");
  });
});

describe("datetime-local values", () => {
  it("round-trips through the local input format", () => {
    const date = new Date(2026, 11, 15, 6, 30);
    expect(toLocalInputValue(date)).toBe("2026-12-15T06:30");
    expect(localInputToIso("2026-12-15T06:30")).toBe(date.toISOString());
  });
});

describe("nextHour", () => {
  it("moves to the start of the next hour", () => {
    expect(nextHour(new Date(2026, 11, 15, 6, 30, 12))).toEqual(new Date(2026, 11, 15, 7, 0, 0));
  });
});

describe("addHours", () => {
  it("adds whole hours to an ISO time", () => {
    expect(addHours("2026-12-15T14:00:00+00:00", 30).toISOString()).toBe("2026-12-16T20:00:00.000Z");
  });
});

describe("routeSummary", () => {
  const levels = ["Low", "Moderate", "High", "Severe", "No Travel"];
  const route = (miles_by_level: number[]): Route => ({
    id: "A",
    length_miles: 885.4,
    duration_s: 47160,
    miles_by_level,
    average_risk: 0,
    no_data_miles: 0,
    path: [],
    checkpoints: [],
  });

  it("gives length, time and the Severe and High miles", () => {
    expect(routeSummary(route([800.4, 60, 25, 0, 0]), levels)).toBe(
      "Route A · 885.4 mi · 13h 06m · Severe 0 mi · High 25 mi",
    );
  });

  it("leads with No Travel miles when there are any", () => {
    expect(routeSummary(route([800, 0, 0, 10, 75.4]), levels)).toBe(
      "Route A · 885.4 mi · 13h 06m · No Travel 75.4 mi · Severe 10 mi · High 0 mi",
    );
  });
});

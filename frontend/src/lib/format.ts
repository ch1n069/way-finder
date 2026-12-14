import type { Route } from "../api/types";

const HOUR_S = 3600;

/** 47557 → "13h 13m". */
export function formatDuration(seconds: number): string {
  const totalMinutes = Math.round(seconds / 60);
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  return `${hours}h ${String(minutes).padStart(2, "0")}m`;
}

const timeFormat = new Intl.DateTimeFormat(undefined, {
  weekday: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZoneName: "short",
});

/** In the browser's time zone, e.g. "Tue 06:00 PST". */
export function formatTime(value: string | Date): string {
  return timeFormat.format(typeof value === "string" ? new Date(value) : value);
}

export function addHours(iso: string, hours: number): Date {
  return new Date(new Date(iso).getTime() + hours * HOUR_S * 1000);
}

/** A Date as the "YYYY-MM-DDTHH:mm" local value a datetime-local input expects. */
export function toLocalInputValue(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** A datetime-local value (browser time) as ISO 8601 UTC, which the API accepts. */
export function localInputToIso(value: string): string {
  return new Date(value).toISOString();
}

/** The start of the next whole hour. */
export function nextHour(now: Date): Date {
  const next = new Date(now);
  next.setHours(now.getHours() + 1, 0, 0, 0);
  return next;
}

/** "Route A · 885.4 mi · 13h 06m · Severe 0 mi · High 25 mi", for the route line on the map. */
export function routeSummary(route: Route, riskLevels: string[]): string {
  const [, , high, severe, noTravel] = route.miles_by_level;
  const risky = [
    ...(noTravel > 0 ? [`${riskLevels[4]} ${noTravel} mi`] : []),
    `${riskLevels[3]} ${severe} mi`,
    `${riskLevels[2]} ${high} mi`,
  ];
  return [`Route ${route.id}`, `${route.length_miles} mi`, formatDuration(route.duration_s), ...risky].join(" · ");
}

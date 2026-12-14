import { useState, type FormEvent } from "react";
import { INTERVALS_MILES, type IntervalMiles, type Place } from "../../api/types";
import { localInputToIso, nextHour, toLocalInputValue } from "../../lib/format";
import { useTripStore } from "../../store/tripStore";
import { PlaceSearch } from "./PlaceSearch";

const DEFAULT_LOAD_LB = "40000";
const DEFAULT_INTERVAL: IntervalMiles = 25;

interface Props {
  loading: boolean;
  /** Per-field messages from the backend's last 400. */
  serverErrors: Record<string, string>;
}

export function TripForm({ loading, serverErrors }: Props) {
  const trip = useTripStore((s) => s.trip);
  const submitTrip = useTripStore((s) => s.submitTrip);
  const [origin, setOrigin] = useState<Place | null>(null);
  const [destination, setDestination] = useState<Place | null>(null);
  const [departure, setDeparture] = useState(() => toLocalInputValue(nextHour(new Date())));
  const [load, setLoad] = useState(DEFAULT_LOAD_LB);
  const [interval, setIntervalMiles] = useState<IntervalMiles>(DEFAULT_INTERVAL);
  const [clientErrors, setClientErrors] = useState<Record<string, string>>({});
  const errors = { ...serverErrors, ...clientErrors };

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const found: Record<string, string> = {};
    if (!origin) found.origin = "Pick a place from the list.";
    if (!destination) found.destination = "Pick a place from the list.";
    if (!departure) found.departure = "Enter a departure date and time.";
    if (load.trim() === "" || !Number.isFinite(Number(load))) found.load_lb = "Enter the load in pounds.";
    setClientErrors(found);
    if (Object.keys(found).length || !origin || !destination) return;
    submitTrip({
      origin: { lat: origin.lat, lon: origin.lon },
      destination: { lat: destination.lat, lon: destination.lon },
      departure: localInputToIso(departure),
      load_lb: Number(load),
      interval_miles: interval,
    });
  }

  function changeInterval(value: IntervalMiles) {
    setIntervalMiles(value);
    // Re-plan the trip on screen; the answer may already be cached.
    if (trip) submitTrip({ ...trip, interval_miles: value });
  }

  return (
    <form className="space-y-3" onSubmit={onSubmit} noValidate>
      <PlaceSearch label="Origin" value={origin} onChange={setOrigin} error={errors.origin} />
      <PlaceSearch label="Destination" value={destination} onChange={setDestination} error={errors.destination} />
      <div className="grid grid-cols-2 gap-3">
        <label className="block">
          <span className="text-xs font-medium text-slate-600">Departure</span>
          <input
            type="datetime-local"
            className={`mt-1 w-full rounded-md border px-2 py-2 text-sm ${errors.departure ? "border-red-500" : "border-slate-300"}`}
            value={departure}
            onChange={(event) => setDeparture(event.target.value)}
            aria-invalid={Boolean(errors.departure)}
          />
          {errors.departure && <span className="mt-1 block text-xs text-red-600">{errors.departure}</span>}
        </label>
        <label className="block">
          <span className="text-xs font-medium text-slate-600">Load (lb)</span>
          <input
            type="number"
            min={0}
            step={1000}
            inputMode="numeric"
            className={`mt-1 w-full rounded-md border px-3 py-2 text-sm ${errors.load_lb ? "border-red-500" : "border-slate-300"}`}
            value={load}
            onChange={(event) => setLoad(event.target.value)}
            aria-invalid={Boolean(errors.load_lb)}
          />
          {errors.load_lb && <span className="mt-1 block text-xs text-red-600">{errors.load_lb}</span>}
        </label>
      </div>
      <fieldset>
        <legend className="text-xs font-medium text-slate-600">Weather checkpoint every</legend>
        <div className="mt-1 grid grid-cols-3 overflow-hidden rounded-md border border-slate-300 text-sm">
          {INTERVALS_MILES.map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={interval === value}
              className={`py-1.5 ${interval === value ? "bg-slate-800 text-white" : "hover:bg-slate-50"}`}
              onClick={() => changeInterval(value)}
            >
              {value} mi
            </button>
          ))}
        </div>
      </fieldset>
      <button
        type="submit"
        disabled={loading}
        className="w-full rounded-md bg-blue-600 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-60"
      >
        {loading ? "Planning…" : "Plan route"}
      </button>
    </form>
  );
}

import { useTripPlan } from "./api/queries";
import { TripForm } from "./features/trip-form/TripForm";
import { TripMap } from "./features/map/TripMap";
import { RouteList } from "./features/routes/RouteList";
import { useTripStore } from "./store/tripStore";

export default function App() {
  const trip = useTripStore((s) => s.trip);
  const { data: plan, error, isFetching, isPlaceholderData } = useTripPlan(trip);
  // While a new plan loads, the old one stays on screen but is marked stale.
  const shownPlan = error ? undefined : plan;

  return (
    <div className="flex h-screen text-slate-800">
      <aside className="flex w-[380px] flex-none flex-col overflow-y-auto border-r border-slate-200 bg-white">
        <header className="px-5 pt-5 pb-3">
          <h1 className="text-lg font-semibold">Weather-aware truck routing</h1>
          <p className="text-xs text-slate-500">Up to three routes, checked against the forecast at your ETA. Click a route to see its checkpoints.</p>
        </header>
        <div className="px-5">
          <TripForm loading={isFetching} serverErrors={error?.fieldErrors ?? {}} />
        </div>
        <div className="space-y-3 px-5 py-4" aria-live="polite" aria-busy={isFetching}>
          {error && !Object.keys(error.fieldErrors).length && (
            <p role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-800">
              {error.message}
            </p>
          )}
          {!trip && <p className="text-sm text-slate-500">Enter a trip to compare routes and weather risk.</p>}
          {shownPlan && (
            <div className={isPlaceholderData ? "opacity-50" : undefined}>
              <RouteList plan={shownPlan} />
            </div>
          )}
        </div>
      </aside>
      <TripMap plan={shownPlan} />
    </div>
  );
}

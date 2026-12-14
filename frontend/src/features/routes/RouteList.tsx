import type { Route, TripPlan } from "../../api/types";
import { formatDuration, formatTime } from "../../lib/format";
import { RISK_COLORS, routeColor } from "../../lib/risk";
import { useTripStore } from "../../store/tripStore";

/** Warnings, the recommendation and one card per route, best first. */
export function RouteList({ plan }: { plan: TripPlan }) {
  const focusedId = useTripStore((s) => s.focusedRouteId);
  const focusRoute = useTripStore((s) => s.focusRoute);
  const { recommendation } = plan;

  return (
    <section aria-label="Route options" className="space-y-3">
      {plan.warnings.map((warning) => (
        <p key={warning} role="alert" className="rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900">
          ⚠ {warning}
        </p>
      ))}
      <div className="rounded-lg border border-green-200 bg-green-50 p-3">
        <h2 className="text-xs font-semibold tracking-wide text-green-800 uppercase">Recommended: Route {recommendation.route_id}</h2>
        <p className="mt-1 text-sm text-green-900">{recommendation.reason}</p>
        {recommendation.warning && <p className="mt-1 text-sm font-medium text-amber-800">⚠ {recommendation.warning}</p>}
      </div>
      <ol className="space-y-3">
        {plan.ranking.map((id, rank) => {
          const index = plan.routes.findIndex((r) => r.id === id);
          const route = plan.routes[index];
          return (
            <li key={id}>
              <RouteCard
                route={route}
                rank={rank + 1}
                color={routeColor(index)}
                riskLevels={plan.risk_levels}
                recommended={id === recommendation.route_id}
                focused={id === focusedId}
                onFocus={() => focusRoute(id === focusedId ? null : id)}
              />
            </li>
          );
        })}
      </ol>
    </section>
  );
}

interface CardProps {
  route: Route;
  rank: number;
  color: string;
  riskLevels: string[];
  recommended: boolean;
  focused: boolean;
  onFocus: () => void;
}

function RouteCard({ route, rank, color, riskLevels, recommended, focused, onFocus }: CardProps) {
  const arrival = route.checkpoints.at(-1)?.eta;
  const [, moderate, high, severe, noTravel] = route.miles_by_level;
  const border = recommended ? "border-green-500 ring-1 ring-green-500" : "border-slate-200";

  return (
    <button
      type="button"
      onClick={onFocus}
      aria-pressed={focused}
      className={`w-full rounded-lg border p-3 text-left transition hover:shadow ${border} ${focused ? "bg-blue-50/60" : "bg-white"}`}
    >
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-2 font-semibold">
          <span aria-hidden className="inline-block h-3 w-3 rounded-full" style={{ background: color }} />
          Route {route.id}
        </span>
        {recommended ? (
          <span className="rounded bg-green-600 px-2 py-0.5 text-xs text-white">Recommended</span>
        ) : (
          <span className="text-xs text-slate-500">#{rank}</span>
        )}
      </div>
      <RiskBar route={route} riskLevels={riskLevels} />
      <p className="mt-2 text-sm">
        {route.length_miles} mi · {formatDuration(route.duration_s)}
        {arrival && <> · arrives {formatTime(arrival)}</>}
      </p>
      <dl className="mt-1 grid grid-cols-4 gap-1 text-xs text-slate-600">
        {noTravel > 0 && <Stat label="No Travel" value={noTravel} />}
        <Stat label="Severe" value={severe} />
        <Stat label="High" value={high} />
        <Stat label="Moderate" value={moderate} />
        <Stat label="Avg risk" value={route.average_risk} unit="" />
      </dl>
      {route.no_data_miles > 0 && <p className="mt-1 text-xs text-slate-500">No forecast for {route.no_data_miles} mi</p>}
    </button>
  );
}

function Stat({ label, value, unit = " mi" }: { label: string; value: number; unit?: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd className="font-semibold text-slate-800">
        {value}
        {unit}
      </dd>
    </div>
  );
}

/** Share of the route's miles at each risk level, Low to No Travel. */
function RiskBar({ route, riskLevels }: { route: Route; riskLevels: string[] }) {
  const summary = route.miles_by_level
    .map((miles, level) => (miles > 0 ? `${riskLevels[level]} ${miles} mi` : null))
    .filter(Boolean)
    .join(", ");
  return (
    <div role="img" aria-label={`Risk along the route: ${summary}`} className="mt-2 flex h-2.5 overflow-hidden rounded bg-slate-100">
      {route.miles_by_level.map((miles, level) =>
        miles > 0 ? (
          <div
            key={level}
            title={`${riskLevels[level]}: ${miles} mi`}
            style={{ width: `${(miles / route.length_miles) * 100}%`, background: RISK_COLORS[level] }}
          />
        ) : null,
      )}
    </div>
  );
}

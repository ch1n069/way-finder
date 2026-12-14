import { CircleMarker, Polyline, Tooltip } from "react-leaflet";
import type { Checkpoint, Route } from "../../api/types";
import { formatTime, routeSummary } from "../../lib/format";
import { riskColor, routeColor } from "../../lib/risk";

interface Props {
  routes: Route[];
  riskLevels: string[];
  emphasizedId: string;
  recommendedId: string;
}

/**
 * Every route's line and checkpoints, the emphasized route drawn last: thickest line, full-size dots.
 * The other routes' dots are smaller and faded so they do not hide the lines at 10-mile spacing.
 * Give it `key={emphasizedId}`: Leaflet keeps the draw order from when layers were added.
 */
export function RouteLayers({ routes, riskLevels, emphasizedId, recommendedId }: Props) {
  const ordered = routes
    .map((route, index) => ({ route, color: routeColor(index) }))
    .sort((a, b) => Number(a.route.id === emphasizedId) - Number(b.route.id === emphasizedId));

  return (
    <>
      {ordered.map(({ route, color }) => {
        const emphasized = route.id === emphasizedId;
        return (
          <Polyline
            key={route.id}
            positions={route.path}
            pathOptions={{ color, weight: emphasized ? 6 : 4, opacity: emphasized ? 0.95 : 0.5 }}
          >
            <Tooltip sticky>
              {routeSummary(route, riskLevels)}
              {route.id === recommendedId && " · Recommended"}
            </Tooltip>
          </Polyline>
        );
      })}
      {ordered.flatMap(({ route }) => {
        const emphasized = route.id === emphasizedId;
        return route.checkpoints.map((checkpoint) => (
          <CircleMarker
            key={`${route.id}-${checkpoint.mile}`}
            center={[checkpoint.lat, checkpoint.lon]}
            radius={emphasized ? 5 : 3}
            pathOptions={{
              color: "#fff",
              weight: emphasized ? 1.5 : 1,
              fillColor: riskColor(checkpoint.risk),
              fillOpacity: emphasized ? 1 : 0.7,
            }}
          >
            <Tooltip>
              <CheckpointDetails routeId={route.id} checkpoint={checkpoint} riskLevels={riskLevels} />
            </Tooltip>
          </CircleMarker>
        ));
      })}
    </>
  );
}

function CheckpointDetails({ routeId, checkpoint, riskLevels }: { routeId: string; checkpoint: Checkpoint; riskLevels: string[] }) {
  const { weather, risk } = checkpoint;
  return (
    <div className="text-xs leading-5">
      <div className="font-semibold">
        Route {routeId} · mile {checkpoint.mile}
      </div>
      <div>ETA {formatTime(checkpoint.eta)}</div>
      {weather ? (
        <>
          <div>
            Wind {weather.wind_mph} mph · rain {weather.rain_in_hr} in/h · snow {weather.snow_in_hr} in/h
          </div>
          <div>
            Risk: <strong>{risk == null ? "No data" : riskLevels[risk]}</strong>
          </div>
        </>
      ) : (
        <div>No forecast for this point.</div>
      )}
    </div>
  );
}

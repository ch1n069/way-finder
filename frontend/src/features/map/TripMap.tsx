import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect } from "react";
import { MapContainer, TileLayer, useMap } from "react-leaflet";
import type { Route, TripPlan } from "../../api/types";
import { useTripStore } from "../../store/tripStore";
import { HeatmapControls } from "./HeatmapControls";
import { HeatmapLayer } from "./HeatmapLayer";
import { RouteLayers } from "./RouteLayers";

const US_CENTER: [number, number] = [39.5, -98.35];
const FIT_PADDING_TOP_LEFT: [number, number] = [40, 40];
// The heatmap controls cover about 130 px at the bottom of the map.
const FIT_PADDING_BOTTOM_RIGHT: [number, number] = [40, 160];
// Open-Meteo's data is CC BY 4.0, which requires this credit.
const ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors | ' +
  'Weather data by <a href="https://open-meteo.com/">Open-Meteo.com</a>';

export function TripMap({ plan }: { plan: TripPlan | undefined }) {
  const focusedId = useTripStore((s) => s.focusedRouteId);
  const emphasizedId = focusedId ?? plan?.recommendation.route_id ?? "";

  return (
    <div className="relative flex-1">
      {/* Canvas renderer: hundreds of checkpoints and cells draw faster than as SVG elements. */}
      <MapContainer className="absolute inset-0" center={US_CENTER} zoom={4} preferCanvas>
        <TileLayer
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
          attribution={ATTRIBUTION}
        />
        {plan && (
          <>
            <HeatmapLayer cells={plan.heatmap.cells} />
            <RouteLayers
              key={emphasizedId}
              routes={plan.routes}
              riskLevels={plan.risk_levels}
              emphasizedId={emphasizedId}
              recommendedId={plan.recommendation.route_id}
            />
            <FitToRoutes routes={plan.routes} focusedId={focusedId} />
          </>
        )}
      </MapContainer>
      {plan && <HeatmapControls heatmap={plan.heatmap} riskLevels={plan.risk_levels} />}
    </div>
  );
}

/** Zooms to the focused route, or to all routes when a plan arrives. */
function FitToRoutes({ routes, focusedId }: { routes: Route[]; focusedId: string | null }) {
  const map = useMap();
  useEffect(() => {
    const shown = focusedId ? routes.filter((r) => r.id === focusedId) : routes;
    const points = shown.flatMap((r) => r.path);
    if (points.length) map.fitBounds(L.latLngBounds(points), {
        paddingTopLeft: FIT_PADDING_TOP_LEFT,
        paddingBottomRight: FIT_PADDING_BOTTOM_RIGHT,
      });
  }, [map, routes, focusedId]);
  return null;
}

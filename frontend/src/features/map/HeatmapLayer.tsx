import L from "leaflet";
import { useEffect, useRef } from "react";
import { useMap } from "react-leaflet";
import type { HeatmapCell } from "../../api/types";
import { riskColor } from "../../lib/risk";
import { useTripStore } from "../../store/tripStore";

const PANE = "heatmap";
// Below Leaflet's overlay pane (400), so routes and checkpoints stay on top.
const PANE_Z_INDEX = "350";

/**
 * Draws the cells once per plan, then only recolors them when the hour changes:
 * the slider never re-renders React components or creates map layers.
 */
export function HeatmapLayer({ cells }: { cells: HeatmapCell[] }) {
  const map = useMap();
  const hour = useTripStore((s) => s.heatmapHour);
  const visible = useTripStore((s) => s.heatmapVisible);
  const group = useRef<L.LayerGroup | null>(null);
  const rects = useRef<L.Rectangle[]>([]);

  useEffect(() => {
    const pane = map.getPane(PANE) ?? map.createPane(PANE);
    pane.style.zIndex = PANE_Z_INDEX;
    rects.current = cells.map((c) =>
      L.rectangle(
        [
          [c.south, c.west],
          [c.north, c.east],
        ],
        { pane: PANE, weight: 0, interactive: false },
      ),
    );
    const layer = L.layerGroup(rects.current);
    group.current = layer;
    return () => {
      layer.remove();
      group.current = null;
      rects.current = [];
    };
  }, [map, cells]);

  useEffect(() => {
    const layer = group.current;
    if (!layer) return;
    if (visible) layer.addTo(map);
    else layer.remove();
  }, [map, cells, visible]);

  useEffect(() => {
    rects.current.forEach((rect, i) => {
      const level = cells[i].risk[hour];
      rect.setStyle({ fillColor: riskColor(level), fillOpacity: level == null ? 0.12 : 0.35 });
    });
  }, [cells, hour]);

  return null;
}

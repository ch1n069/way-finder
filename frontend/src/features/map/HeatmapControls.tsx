import type { Heatmap } from "../../api/types";
import { addHours, formatTime } from "../../lib/format";
import { NO_DATA_COLOR, RISK_COLORS } from "../../lib/risk";
import { useTripStore } from "../../store/tripStore";

export function HeatmapControls({ heatmap, riskLevels }: { heatmap: Heatmap; riskLevels: string[] }) {
  const hour = useTripStore((s) => s.heatmapHour);
  const visible = useTripStore((s) => s.heatmapVisible);
  const setHour = useTripStore((s) => s.setHeatmapHour);
  const setVisible = useTripStore((s) => s.setHeatmapVisible);
  const time = formatTime(addHours(heatmap.start, hour));

  return (
    <div className="absolute inset-x-4 bottom-6 z-[1000] mx-auto max-w-3xl rounded-lg border border-slate-200 bg-white/95 px-4 py-3 shadow-lg">
      <div className="flex items-center gap-4">
        <label className="flex items-center gap-2 text-sm font-medium">
          <input type="checkbox" checked={visible} onChange={(event) => setVisible(event.target.checked)} />
          Weather risk
        </label>
        <input
          type="range"
          min={0}
          max={heatmap.hours - 1}
          value={hour}
          disabled={!visible}
          onChange={(event) => setHour(Number(event.target.value))}
          className="flex-1 accent-blue-600"
          aria-label="Hours after departure"
          aria-valuetext={`${time}, ${hour} hours after departure`}
        />
        <output className="w-44 text-right text-sm tabular-nums">
          {time} <span className="text-slate-500">(+{hour} h)</span>
        </output>
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
        {riskLevels.map((label, level) => (
          <LegendItem key={label} color={RISK_COLORS[level]} label={label} />
        ))}
        <LegendItem color={NO_DATA_COLOR} label="No data" />
      </ul>
    </div>
  );
}

function LegendItem({ color, label }: { color: string; label: string }) {
  return (
    <li className="flex items-center gap-1">
      <span aria-hidden className="inline-block h-3 w-3 rounded-sm" style={{ background: color }} />
      {label}
    </li>
  );
}

import type { RiskLevel } from "../api/types";

/** Indexed by RiskLevel: Low, Moderate, High, Severe, No Travel. */
export const RISK_COLORS = ["#16a34a", "#eab308", "#f97316", "#dc2626", "#7e22ce"] as const;
export const NO_DATA_COLOR = "#94a3b8";

export function riskColor(level: RiskLevel | null | undefined): string {
  return level == null ? NO_DATA_COLOR : RISK_COLORS[level];
}

// Route colors avoid the risk palette so a line is never read as a risk level.
const ROUTE_COLORS = ["#2563eb", "#0e7490", "#475569"] as const;

export function routeColor(index: number): string {
  return ROUTE_COLORS[index % ROUTE_COLORS.length];
}

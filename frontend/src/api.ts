// Set at build time (Vite inlines it): .env.development locally, a Docker build arg in production.
export const API_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export interface Health {
  status: string;
}

export async function getHealth(): Promise<Health> {
  const response = await fetch(`${API_URL}/api/health`);
  if (!response.ok) throw new Error(`Health check failed: ${response.status}`);
  return response.json() as Promise<Health>;
}

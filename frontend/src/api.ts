export type RuleName = "duplicate" | "round_number" | "outlier";

// Mirrors the API's AnomalyOut. amount is a string on purpose: the API sends
// money as strings so it never passes through floating point in transit.
export interface Anomaly {
  id: number;
  rule: RuleName;
  reason: string;
  vendor: string;
  amount: string;
  posted: string; // YYYY-MM-DD
}

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export async function fetchAnomalies(
  rules: RuleName[] = [],
  limit = 1000,
): Promise<Anomaly[]> {
  const params = new URLSearchParams({ limit: String(limit) });
  for (const rule of rules) {
    params.append("rule", rule);
  }

  const response = await fetch(`${API_URL}/anomalies?${params}`);
  if (!response.ok) {
    throw new Error(`API error ${response.status}`);
  }
  return response.json();
}
import { useEffect, useMemo, useState } from "react";
import { fetchAnomalies } from "./api";
import type { Anomaly, RuleName } from "./api";
import AnomalyTable from "./components/AnomalyTable";
import RuleChart from "./components/RuleChart";

type Filter = "all" | RuleName;

interface Result {
  anomalies: Anomaly[];
  error: string | null;
}

export default function App() {
  const [filter, setFilter] = useState<Filter>("all");
  const [result, setResult] = useState<Result | null>(null);

  // Fetch everything once. The chart always shows all rules, and the table
  // filter is applied locally, so changing the filter needs no new request.
  useEffect(() => {
    let cancelled = false;
    fetchAnomalies()
      .then((anomalies) => {
        if (!cancelled) setResult({ anomalies, error: null });
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        const message = error instanceof Error ? error.message : "Request failed";
        setResult({ anomalies: [], error: message });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const visible = useMemo(() => {
    if (result === null) return [];
    if (filter === "all") return result.anomalies;
    return result.anomalies.filter((a) => a.rule === filter);
  }, [result, filter]);

  return (
    <main>
      <h1>Anomaly Checker</h1>

      {result === null && <p>Loading...</p>}
      {result?.error && (
        <p role="alert">
          Could not load anomalies ({result.error}). Is the API running on port 8000?
        </p>
      )}
      {result && !result.error && (
        <>
          <RuleChart anomalies={result.anomalies} />

          <label>
            Rule{" "}
            <select
              value={filter}
              onChange={(e) => setFilter(e.target.value as Filter)}
            >
              <option value="all">All rules</option>
              <option value="duplicate">Duplicates</option>
              <option value="round_number">Round numbers</option>
              <option value="outlier">Outliers</option>
            </select>
          </label>

          <p>{visible.length} flagged transactions</p>
          <AnomalyTable anomalies={visible} />
        </>
      )}
    </main>
  );
}
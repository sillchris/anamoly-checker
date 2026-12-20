import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Anomaly, RuleName } from "../api";

const LABELS: Record<RuleName, string> = {
  duplicate: "Duplicates",
  round_number: "Round numbers",
  outlier: "Outliers",
};

export default function RuleChart({ anomalies }: { anomalies: Anomaly[] }) {
  const data = (Object.keys(LABELS) as RuleName[]).map((rule) => ({
    rule: LABELS[rule],
    count: anomalies.filter((a) => a.rule === rule).length,
  }));

  return (
    <section aria-label="Flagged transactions by rule">
      <h2>Flagged transactions by rule</h2>
      <ResponsiveContainer width="100%" height={240}>
        <BarChart data={data}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="rule" />
          <YAxis allowDecimals={false} />
          <Tooltip />
          <Bar dataKey="count" fill="#4f6bed" />
        </BarChart>
      </ResponsiveContainer>
    </section>
  );
}
import { useMemo, useState } from "react";
import type { Anomaly } from "../api";

type SortKey = "id" | "vendor" | "amount" | "posted" | "rule";

const COLUMNS: { key: SortKey; label: string }[] = [
  { key: "id", label: "ID" },
  { key: "vendor", label: "Vendor" },
  { key: "amount", label: "Amount" },
  { key: "posted", label: "Date" },
  { key: "rule", label: "Rule" },
];

function compare(a: Anomaly, b: Anomaly, key: SortKey): number {
  if (key === "id") return a.id - b.id;
  // Parse only for ordering; the table still displays the original string.
  if (key === "amount") return parseFloat(a.amount) - parseFloat(b.amount);
  return a[key].localeCompare(b[key]);
}

export default function AnomalyTable({ anomalies }: { anomalies: Anomaly[] }) {
  const [sortKey, setSortKey] = useState<SortKey>("id");
  const [ascending, setAscending] = useState(true);

  const sorted = useMemo(() => {
    const rows = [...anomalies].sort((a, b) => compare(a, b, sortKey));
    return ascending ? rows : rows.reverse();
  }, [anomalies, sortKey, ascending]);

  function toggleSort(key: SortKey) {
    if (key === sortKey) {
      setAscending(!ascending);
    } else {
      setSortKey(key);
      setAscending(true);
    }
  }

  return (
    <table>
      <thead>
        <tr>
          {COLUMNS.map(({ key, label }) => (
            <th key={key}>
              <button type="button" onClick={() => toggleSort(key)}>
                {label}
                {key === sortKey ? (ascending ? " ▲" : " ▼") : ""}
              </button>
            </th>
          ))}
          <th>Reason</th>
        </tr>
      </thead>
      <tbody>
        {sorted.map((a) => (
          <tr key={`${a.id}-${a.rule}`}>
            <td>{a.id}</td>
            <td>{a.vendor}</td>
            <td className="amount">{a.amount}</td>
            <td>{a.posted}</td>
            <td>{a.rule}</td>
            <td>{a.reason}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
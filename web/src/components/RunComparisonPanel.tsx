import { useState } from "react";
import { useCompareRuns, useStrategyRuns } from "../api/hooks";
import { apiErrorMessage } from "../api/client";
import { money } from "../lib/format";

/**
 * Compare two runs of the same strategy.
 *
 * "Incomparable" is rendered as an answer, not an error: the API says why
 * per dimension (window, cost model, risk overlay) and returns `stats: null`.
 * Showing a side-by-side diff of two runs measured under different rules
 * would read as "measured, and identical", which is worse than saying nothing.
 */
export default function RunComparisonPanel({ strategyId }: { strategyId: string }) {
  const [selfId, setSelfId] = useState<string>("");
  const [otherId, setOtherId] = useState<string>("");
  const { data: runs } = useStrategyRuns(strategyId);
  const compare = useCompareRuns(selfId || null, otherId || null);

  const options = (runs ?? []).filter((r) => r.status === "COMPLETED");

  return (
    <div className="card" style={{ display: "flex", flexDirection: "column", gap: 8 }} data-testid="run-comparison">
      <strong>Compare two runs</strong>
      <span className="muted" style={{ fontSize: 12 }}>
        Answers whether two runs are the same experiment, and only then how they
        differ.
      </span>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <label className="col" style={{ gap: 4 }}>
          <span className="muted">Run A</span>
          <select value={selfId} onChange={(e) => setSelfId(e.target.value)} aria-label="comparison run a">
            <option value="">…</option>
            {options.map((r) => (
              <option key={r.id} value={r.id}>
                {r.id.slice(0, 8)} · v{r.strategy_version} · {r.status}
              </option>
            ))}
          </select>
        </label>
        <label className="col" style={{ gap: 4 }}>
          <span className="muted">Run B</span>
          <select value={otherId} onChange={(e) => setOtherId(e.target.value)} aria-label="comparison run b">
            <option value="">…</option>
            {options.map((r) => (
              <option key={r.id} value={r.id}>
                {r.id.slice(0, 8)} · v{r.strategy_version} · {r.status}
              </option>
            ))}
          </select>
        </label>
      </div>

      {compare.error && <div className="error-text">{apiErrorMessage(compare.error)}</div>}

      {compare.data && !compare.data.comparable && (
        <div className="col" style={{ gap: 4 }} data-testid="comparison-incomparable">
          <span className="neg">Not comparable</span>
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {compare.data.reasons.map((r, i) => (
              <li key={i} className="muted" style={{ fontSize: 12 }}>
                <strong>{r.dimension}</strong>: {r.detail}
              </li>
            ))}
          </ul>
        </div>
      )}

      {compare.data?.comparable && compare.data.stats && (
        <table data-testid="comparison-stats">
          <thead>
            <tr>
              <th>metric</th>
              <th>A</th>
              <th>B</th>
              <th>diff</th>
            </tr>
          </thead>
          <tbody>
            {Object.keys(compare.data.stats.diff).map((k) => (
              <tr key={k}>
                <td>{k}</td>
                <td>{money(compare.data!.stats!.self[k] ?? null)}</td>
                <td>{money(compare.data!.stats!.other[k] ?? null)}</td>
                <td>{money(compare.data!.stats!.diff[k] ?? null)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

// Explains execution and recovery status and shows saved quote and provider evidence.

import type { WirelessOrder } from "../workspaceTypes";
import { state, usd } from "../format";

export function ExecutionEvidence({ sale }: { sale: WirelessOrder }) {
  if (!sale.correlation) return null;
  const progress = sale.state === "PROCESSING";
  return (
    <div className="execution">
      <small>
        {sale.correlation} · {sale.quote.rules}
      </small>
      {progress && (
        <p role="status">In progress · {state(sale.step || "dispatch")}. Do not resubmit.</p>
      )}
      {sale.state === "PROVISION_PENDING" && (
        <p>
          eSIM timed out. Stock is held and payment is authorized. A successful retry will capture
          the original authorization.
        </p>
      )}
      {sale.state === "REVIEW" && <p>Payment status is uncertain. Reconcile before continuing.</p>}
      {sale.failure && <p>{sale.failure.reason} Inventory released.</p>}
      <details>
        <summary>Execution evidence</summary>
        <small>
          {sale.executor || "Awaiting decision"} · {sale.approved_by || sale.actor}
        </small>
        {sale.run && <small>Copilot · {sale.run}</small>}
        {sale.workflow && <small>Workflow · {sale.workflow}</small>}
        {sale.versions?.map((q) => (
          <div key={q.revision} className="split">
            <span>
              Quote v{q.revision} · {q.rules}
            </span>
            {usd(q.monthly)}/mo
          </div>
        ))}
        {Object.entries(sale.provider || {}).map(([step, result]) => (
          <div className="split" key={step}>
            <span>
              {state(step)} · {result.ref.slice(0, 8)}
            </span>
            <b>{state(result.status)}</b>
          </div>
        ))}
      </details>
    </div>
  );
}

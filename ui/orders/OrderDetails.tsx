// Displays a saved order, collects consent for its current quote and exposes state-specific recovery actions.

import { Clock3, Sparkles, Printer, ShieldCheck } from "lucide-react";
import type { WorkspaceSnapshot, AuditEvent, WirelessOrder } from "../workspaceTypes";
import { stamp, state, usd } from "../format";
import { ExecutionEvidence } from "./ExecutionEvidence";
import { QuoteBreakdown } from "../quotes/QuoteBreakdown";
import { OrderStatus, pendingOrderStates } from "./OrderStatus";

function Timeline({ events }: { events: AuditEvent[] }) {
  return (
    <div className="timeline">
      {events.map((e, i) => (
        <div key={i}>
          <i />
          <b>{state(e.kind)}</b>
          <small>{stamp(e.time)}</small>
          <p>{e.note}</p>
        </div>
      ))}
    </div>
  );
}
export function OrderDetails({
  sale,
  catalog,
  busy,
  thinking,
  agreed,
  agree,
  decide,
  onLater,
  canSell,
  canAssist,
  canRecover,
  onExplain,
}: {
  sale: WirelessOrder;
  catalog: Pick<WorkspaceSnapshot, "scenarios" | "plans" | "actions">;
  busy: boolean;
  thinking: boolean;
  agreed: boolean;
  agree: (ok: boolean) => void;
  decide: (decision: "approve" | "decline" | "recover") => void;
  onLater: () => void;
  canSell: boolean;
  canAssist: boolean;
  canRecover: boolean;
  onExplain: () => void;
}) {
  const original = sale.versions?.find((quote) => quote.revision === 1);
  return (
    <>
      <div className="spread">
        <b>{sale.name}</b>
        <OrderStatus value={sale.state} />
      </div>
      <small>
        {sale.account} · {sale.id} · v{sale.quote.revision}
      </small>
      {sale.receipt && (
        <div className="receipt">
          Simulated receipt · {sale.receipt}
          <small>{sale.affected?.join(", ")}</small>
        </div>
      )}
      {sale.quote.revision > 1 && (
        <p className="alert">
          The estimated monthly bill changed{original && ` from ${usd(original.monthly)} to ${usd(sale.quote.monthly)}`}.
          Review the revised quote with the customer.
        </p>
      )}
      <ExecutionEvidence sale={sale} />
      <QuoteBreakdown q={sale.quote} catalog={catalog} />
      {canSell && sale.state === "AWAITING_APPROVAL" && (
        <>
          <p className="expires">
            <Clock3 size={15} />
            Expires {stamp(sale.expires)} · {catalog.scenarios[sale.draft.scenario]}
          </p>
          <label className="check approval">
            <input type="checkbox" checked={agreed} onChange={(e) => agree(e.target.checked)} />
            Customer approves this wireless order and its terms.
          </label>
          <button
            className="primary wide"
            disabled={!agreed || busy}
            onClick={() => decide("approve")}
          >
            <ShieldCheck size={17} />
            Submit simulated order
          </button>
          <div className="spread">
            <button className="text" disabled={busy} onClick={() => decide("decline")}>
              Decline
            </button>
            <button className="text" onClick={onLater}>
              Save for later
            </button>
          </div>
        </>
      )}
      {canRecover && pendingOrderStates.includes(sale.state) && (
        <button className="primary wide" disabled={busy} onClick={() => decide("recover")}>
          {sale.state === "PROCESSING"
            ? "Resume stalled workflow"
            : sale.state === "PROVISION_PENDING"
              ? "Retry eSIM provisioning"
              : sale.state === "REVIEW"
                ? "Reconcile with payment ledger"
                : "Retry activation only"}
        </button>
      )}
      {sale.receipt && (
        <button className="secondary wide" onClick={() => window.print()}>
          <Printer size={16} />
          Print receipt
        </button>
      )}
      <button className="ai wide" disabled={thinking || !canAssist} onClick={onExplain}>
        <Sparkles size={16} />
        Explain transaction
      </button>
      <h2>Transaction history</h2>
      <Timeline events={sale.events || []} />
    </>
  );
}

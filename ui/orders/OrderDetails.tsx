// Displays a saved order, collects consent for its current quote and exposes state-specific recovery actions.

import { Clock3, Sparkles, Printer, ShieldCheck } from "lucide-react";
import type { Data, Audit, Sale } from "../types";
import { stamp, state } from "../format";
import { Execution } from "./Execution";
import { Breakdown } from "../sales/Breakdown";
import { Status, pending } from "./Status";

function Timeline({ events }: { events: Audit[] }) {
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
  scenarios,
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
  sale: Sale;
  scenarios: Data["scenarios"];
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
  return (
    <>
      <div className="spread">
        <b>{sale.name}</b>
        <Status value={sale.state} />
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
          A simulated price increase of $5/month changed this quote. Review the updated total.
        </p>
      )}
      <Execution sale={sale} />
      <Breakdown q={sale.quote} />
      {canSell && sale.state === "AWAITING_APPROVAL" && (
        <>
          <p className="expires">
            <Clock3 size={15} />
            Expires {stamp(sale.expires)} · {scenarios[sale.draft.scenario]}
          </p>
          <label className="check approval">
            <input type="checkbox" checked={agreed} onChange={(e) => agree(e.target.checked)} />
            Customer approves this simulated quote and terms.
          </label>
          <button
            className="primary wide"
            disabled={!agreed || busy}
            onClick={() => decide("approve")}
          >
            <ShieldCheck size={17} />
            Approve simulated order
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
      {canRecover && pending.includes(sale.state) && (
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

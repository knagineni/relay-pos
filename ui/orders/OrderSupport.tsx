// Surfaces orders that need attention and recent failed or interrupted transactions.

import { ArrowRight, CheckCircle2 } from "lucide-react";
import type { WirelessOrder } from "../workspaceTypes";
import { OrderList } from "./OrderList";

export function OrderSupport({
  sales,
  issues,
  onOpen,
  onSimulate,
}: {
  sales: WirelessOrder[];
  issues: WirelessOrder[];
  onOpen: (id: string) => void;
  onSimulate: () => void;
}) {
  return (
    <>
      <div className="card support">
        <div>
          <h2>Needs attention · {issues.length}</h2>
          <p>Review a failed activation or reconcile a missing response without charging twice.</p>
        </div>
        <button className="secondary" onClick={onSimulate}>
          Simulate failure <ArrowRight size={16} />
        </button>
      </div>
      {issues.length === 0 ? (
        <div className="empty">
          <CheckCircle2 />
          <h3>No unresolved incidents</h3>
          <p>Choose a failure scenario, review a quote and approve the simulated order.</p>
        </div>
      ) : (
        <OrderList items={issues} onOpen={onOpen} />
      )}
      <h2>Recent exceptions</h2>
      <OrderList
        items={sales.filter(
          (s) =>
            [
              "ORDER_FAILED",
              "PROVISION_FAILED",
              "STALE",
              "BLOCKED",
              "EXPIRED",
              "DECLINED",
              "OUT_OF_STOCK",
              "VOID",
            ].includes(s.state) || s.draft.scenario === "timeout",
        )}
        onOpen={onOpen}
      />
    </>
  );
}

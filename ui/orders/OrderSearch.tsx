// Searches order references and filters the order list by quotes awaiting approval.

import { Search, RefreshCw } from "lucide-react";
import type { WirelessOrder } from "../workspaceTypes";
import { OrderList } from "./OrderList";

export function OrderSearch({
  sales,
  filter,
  setFilter,
  onlyPending,
  only,
  onRefresh,
  onOpen,
}: {
  sales: WirelessOrder[];
  filter: string;
  setFilter: (s: string) => void;
  onlyPending: boolean;
  only: (v: boolean) => void;
  onRefresh: () => void;
  onOpen: (id: string) => void;
}) {
  const filtered = sales.filter(
    (s) =>
      (!onlyPending || s.state === "AWAITING_APPROVAL") &&
      [s.name, s.id, s.state, s.account, s.correlation, s.workflow, s.run, s.receipt]
        .join(" ")
        .toLowerCase()
        .includes(filter.toLowerCase()),
  );
  const waiting = sales.filter((s) => s.state === "AWAITING_APPROVAL").length;
  return (
    <>
      <div className="tools">
        <label className="find">
          <Search size={16} />
          <input
            placeholder="Search customer, order or receipt"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </label>
        <button className="secondary" onClick={() => only(!onlyPending)}>
          {onlyPending ? "All orders" : "Awaiting approval · " + waiting}
        </button>
        <button className="square" aria-label="Refresh" onClick={onRefresh}>
          <RefreshCw size={17} />
        </button>
      </div>
      <OrderList items={filtered} onOpen={onOpen} />
    </>
  );
}

// Renders clickable order rows shared by the Orders and Support views.

import { ReceiptText, ArrowUpRight } from "lucide-react";
import type { WirelessOrder } from "../workspaceTypes";
import { usd, stamp } from "../format";
import { OrderStatus } from "./OrderStatus";

export function OrderList({ items, onOpen }: { items: WirelessOrder[]; onOpen: (id: string) => void }) {
  return (
    <div className="orders">
      {!items.length ? (
        <div className="empty">
          <ReceiptText />
          <h3>No matching orders</h3>
          <p>Review a quote in Point of sale to save an order here.</p>
        </div>
      ) : (
        items.map((s) => (
          <button key={s.id} className="orderRow" onClick={() => onOpen(s.id)}>
            <div>
              <strong>{s.name}</strong>
              <small>{s.id}</small>
            </div>
            <span>{stamp(s.created)}</span>
            <OrderStatus value={s.state} />
            <b>{usd(s.quote.monthly)}/mo</b>
            <ArrowUpRight size={16} />
          </button>
        ))
      )}
    </div>
  );
}

// Summarizes the selected customer's lines, current bill and account status.

import { Search, ChevronDown, LockKeyhole, UserPlus } from "lucide-react";
import type { WirelessAccount } from "../workspaceTypes";
import { usd } from "../format";

export function AccountProfile({
  canSell,
  customer,
  setOverlay,
}: {
  canSell: boolean;
  customer: WirelessAccount;
  setOverlay: (value: "customers" | "new") => void;
}) {
  return (
    <div className="profile card">
      <button className="person" onClick={() => setOverlay("customers")}>
        <span className="avatar">
          {customer.name
            .split(" ")
            .map((x) => x[0])
            .join("")
            .slice(0, 2)}
        </span>
        <span>
          <strong>
            {customer.name} <ChevronDown size={15} />
          </strong>
          <small>
            {customer.id} · {customer.region.toLowerCase()} store
          </small>
        </span>
      </button>
      {!customer.masked && (
        <>
          <div className="current">
            <small>Current monthly bill</small>
            <b>{usd(customer.lines.reduce((a, b) => a + b.monthly, 0))}/mo</b>
          </div>
          <div className="current">
            <small>Wireless account</small>
            {customer.locked ? (
              <b>
                <LockKeyhole size={14} /> Locked
              </b>
            ) : (
              <b>
                {customer.lines.length} wireless line{customer.lines.length === 1 ? "" : "s"}
              </b>
            )}
          </div>
        </>
      )}
      <button className="secondary" onClick={() => setOverlay("customers")}>
        <Search size={16} />
        Find wireless account
      </button>
      <button
        disabled={!canSell}
        className="square"
        aria-label="New customer"
        title="New customer"
        onClick={() => setOverlay("new")}
      >
        <UserPlus size={18} />
      </button>
    </div>
  );
}

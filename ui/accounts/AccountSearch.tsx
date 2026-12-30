// Filters the visible accounts by name or ID and opens the selected account.

import { Search, ArrowRight, LockKeyhole, UserPlus } from "lucide-react";
import type { WirelessAccount } from "../workspaceTypes";

export function AccountSearch({
  canSell,
  customers,
  filter,
  setFilter,
  onNew,
  pick,
}: {
  canSell: boolean;
  customers: WirelessAccount[];
  filter: string;
  setFilter: (value: string) => void;
  onNew: () => void;
  pick: (customer: WirelessAccount) => void;
}) {
  return (
    <>
      <div className="tools">
        <label className="find">
          <Search size={16} />
          <input
            data-initial-focus
            placeholder="Name or account ID"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </label>
        <button disabled={!canSell} className="square" aria-label="New account" onClick={onNew}>
          <UserPlus size={18} />
        </button>
      </div>
      {customers
        .filter((x) => (x.name + " " + x.id).toLowerCase().includes(filter.toLowerCase()))
        .map((x) => (
          <button className="account" key={x.id} onClick={() => pick(x)}>
            <span>
              {x.name}
              <small>
                {x.id} · {x.region} ·{" "}
                {x.masked ? "Verification required" : x.lines.length + " lines"}
              </small>
            </span>
            {x.locked ? <LockKeyhole size={16} /> : <ArrowRight size={16} />}
          </button>
        ))}
    </>
  );
}

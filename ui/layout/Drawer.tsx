// Provides the shared side panel for customer search, onboarding, Copilot and order details.

import { X } from "lucide-react";
import type { ReactNode } from "react";
import type { Sale } from "../types";

export type Overlay = "customers" | "new" | "copilot" | "order";

export function Drawer({
  overlay,
  sale,
  busy,
  close,
  children,
}: {
  overlay: Overlay;
  sale: Sale | null;
  busy: boolean;
  close: () => void;
  children: ReactNode;
}) {
  return (
    <div
      className="shade"
      onClick={() => {
        if (!busy) close();
      }}
    >
      <div
        className="drawer"
        role="dialog"
        aria-modal="true"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="spread drawerhead">
          <h2>
            {overlay === "customers"
              ? "Find customer"
              : overlay === "new"
                ? "New demo account"
                : overlay === "copilot"
                  ? "Sales copilot"
                  : sale?.state === "AWAITING_APPROVAL"
                    ? "Review quote"
                    : sale?.receipt
                      ? "Order receipt"
                      : "Order details"}
          </h2>
          <button className="square" aria-label="Close" disabled={busy} onClick={close}>
            <X size={19} />
          </button>
        </div>

        {children}
      </div>
    </div>
  );
}

// Provides the shared side panel for customer search, onboarding, Copilot and order details.

import { X } from "lucide-react";
import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import type { WirelessOrder } from "../workspaceTypes";

export type WorkspacePanel = "customers" | "new" | "copilot" | "order";

export function WorkspaceDrawer({
  overlay,
  sale,
  busy,
  close,
  children,
}: {
  overlay: WorkspacePanel;
  sale: WirelessOrder | null;
  busy: boolean;
  close: () => void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();

  useLayoutEffect(() => {
    const panel = dialog.current!;
    panel.showModal();
    return () => panel.close();
  }, []);

  useLayoutEffect(() => {
    dialog.current?.querySelector<HTMLElement>("[data-initial-focus]")?.focus();
  }, [overlay]);

  return (
    <dialog
      ref={dialog}
      className="shade"
      aria-labelledby={title}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) close();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget && !busy) close();
      }}
    >
      <div className="drawer">
        <div className="spread drawerhead">
          <h2 id={title}>
            {overlay === "customers"
              ? "Find wireless account"
              : overlay === "new"
                ? "New wireless account"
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
    </dialog>
  );
}

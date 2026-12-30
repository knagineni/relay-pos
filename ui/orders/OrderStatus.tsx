// Maps ledger states to status badges and lists the states that need Support attention.

import { state } from "../format";

export const pendingOrderStates = ["ACTIVATION_PENDING", "REVIEW", "PROVISION_PENDING", "PROCESSING"];
export function OrderStatus({ value }: { value: string }) {
  return (
    <span
      className={
        "badge " +
        (value === "COMPLETE"
          ? "green"
          : value === "AWAITING_APPROVAL"
            ? "blue"
            : pendingOrderStates.includes(value)
              ? "warn"
              : "")
      }
    >
      {state(value)}
    </span>
  );
}

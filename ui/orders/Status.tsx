// Maps ledger states to status badges and lists the states that need Support attention.

import { state } from "../format";

export const pending = ["ACTIVATION_PENDING", "REVIEW", "PROVISION_PENDING", "PROCESSING"];
export function Status({ value }: { value: string }) {
  return (
    <span
      className={
        "badge " +
        (value === "COMPLETE"
          ? "green"
          : value === "AWAITING_APPROVAL"
            ? "blue"
            : pending.includes(value)
              ? "warn"
              : "")
      }
    >
      {state(value)}
    </span>
  );
}

// Displays the server's per-line quote and account totals, including unchanged lines and financing.

import type { Quote } from "../types";
import { usd } from "../format";

export function Breakdown({ q }: { q: Quote }) {
  const delta = q.monthly - q.before;
  return (
    <div className="breakdown">
      {q.rows.map((row, i) => (
        <section key={i}>
          <div className="spread">
            <strong>
              {row.device} · {row.plan}
            </strong>
            <b>{usd(row.monthly)}</b>
          </div>
          <small>
            {row.line || "New line"} ·{" "}
            {row.action === "plan"
              ? "Plan change"
              : row.action === "add"
                ? "Add a line"
                : "Upgrade"}
          </small>
          <div className="split">
            <span>Service</span>
            {usd(row.service)}
          </div>
          {row.installment > 0 && (
            <div className="split">
              <span>Phone installment</span>
              {usd(row.installment)}
            </div>
          )}
          {row.credit > 0 && (
            <div className="split credit">
              <span>Credits {row.offer || ""}</span>−{usd(row.credit)}
            </div>
          )}
        </section>
      ))}
      {q.unchanged > 0 && (
        <div className="split">
          <span>Other lines</span>
          {usd(q.unchanged)}
        </div>
      )}
      <div className="total">
        New account total
        <div>
          {usd(q.monthly)}
          <small> / month</small>
        </div>
        <span className={delta <= 0 ? "credit" : ""}>
          {delta === 0
            ? "No monthly change"
            : usd(Math.abs(delta)) +
              (delta < 0 ? " less" : " more") +
              " than " +
              usd(q.before) +
              "/mo"}
        </span>
      </div>
      <div className="spread due">
        <b>Due today</b>
        <b>{usd(q.due)}</b>
      </div>
      <small>
        Includes {usd(q.line_fee ?? 2000)} per added or upgraded line. Device payments and credits
        run for {q.months ?? 24} months. Then {usd(q.after)}/mo if unchanged. Taxes excluded.
      </small>
    </div>
  );
}

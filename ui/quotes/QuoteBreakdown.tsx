// Displays the server's per-line quote and account totals, including unchanged lines and financing.

import type { WorkspaceSnapshot, QuoteRevision } from "../workspaceTypes";
import { usd } from "../format";

export function QuoteBreakdown({ q, catalog }: { q: QuoteRevision; catalog: Pick<WorkspaceSnapshot, "plans" | "actions"> }) {
  const delta = q.monthly - q.before;
  return (
    <div className="breakdown">
      {q.rows.map((row, i) => (
        <section key={i}>
          <div className="spread">
            <strong>
              {row.device} · {catalog.plans[row.plan].name}
            </strong>
            <b>{usd(row.monthly)}</b>
          </div>
          <small>{row.line || "New line of service"} · {catalog.actions[row.action]}</small>
          <div className="split">
            <span>Monthly service charge</span>
            {usd(row.service)}
          </div>
          {row.installment > 0 && (
            <div className="split">
              <span>Equipment installment</span>
              {usd(row.installment)}
            </div>
          )}
          {row.credit > 0 && (
            <div className="split credit">
              <span>Monthly bill credit {row.offer || ""}</span>−{usd(row.credit)}
            </div>
          )}
        </section>
      ))}
      {q.unchanged > 0 && (
        <div className="split">
          <span>Other lines of service</span>
          {usd(q.unchanged)}
        </div>
      )}
      <div className="total">
        Estimated monthly bill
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
      {q.after !== q.monthly && (
        <div className="split">
          <span>Monthly service after installments and credits</span>
          <b>{usd(q.after)}/mo</b>
        </div>
      )}
      <small>
        {q.due > 0 && `Includes ${usd(q.line_fee ?? 2000)} activation or upgrade fee per affected line. `}
        {q.rows.some((row) => row.action !== "plan" && (row.installment || row.credit))
          && `New equipment installments and bill credits run for ${q.months ?? 24} months. `}
        Taxes excluded.
      </small>
    </div>
  );
}

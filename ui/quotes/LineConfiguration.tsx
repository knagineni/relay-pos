// Edits the active line item using device, plan, trade-in and promotion choices.

import { Phone } from "lucide-react";
import type { WorkspaceSnapshot, WirelessAccount, LineChange } from "../workspaceTypes";
import { usd } from "../format";

export function LineConfiguration({
  customer,
  catalog,
  active,
  action,
  update,
  setLine,
}: {
  customer: WirelessAccount;
  catalog: Pick<WorkspaceSnapshot, "actions" | "plans" | "devices" | "trades" | "offers" | "rules">;
  active: LineChange;
  action: (value: string) => void;
  update: (patch: Partial<LineChange>) => void;
  setLine: (line: string) => void;
}) {
  const code = active.action === "add" ? "PROMO-1025" : "PROMO-1024",
    ok =
      catalog.offers[customer.region].includes(code) &&
      (active.action === "add" || active.trade !== "none");

  return (
    <div className="config">
      <div className="seg">
        {Object.entries(catalog.actions).map(([a, name]) => (
          <button
            key={a}
            disabled={!customer.lines.length && a !== "add"}
            onClick={() => action(a)}
            className={active.action === a ? "on" : ""}
          >
            {name}
          </button>
        ))}
      </div>
      {active.action !== "add" && (
        <div className="lineSelect">
          <Phone size={16} />
          <select
            aria-label="Line of service"
            value={active.line}
            onChange={(e) => {
              setLine(e.target.value);
              update({ line: e.target.value });
            }}
          >
            {customer.lines.map((l) => (
              <option key={l.id} value={l.id}>
                {l.id} · {l.device} · {catalog.plans[l.plan].name} · {usd(l.monthly)}/mo · {l.status}
              </option>
            ))}
          </select>
        </div>
      )}
      {active.action !== "plan" && (
        <>
          <h2>Equipment</h2>
          <div className="devices">
            {Object.entries(catalog.devices)
              .filter(([k]) => k !== "own" || active.action === "add")
              .map(([k, v]) => (
                <button
                  key={k}
                  className="tile"
                  aria-pressed={active.sku === k}
                  onClick={() => update({ sku: k })}
                  disabled={v.stock === 0}
                >
                  <strong>{v.name}</strong>
                  <small>
                    {v.storage}
                    {v.color ? " · " + v.color : ""}
                  </small>
                  <b>
                    {v.stock === 0 ? "Sold out" : v.installment ? usd(v.installment) + "/mo" : "$0 equipment"}
                  </b>
                </button>
              ))}
          </div>
        </>
      )}
      <h2>Wireless rate plans</h2>
      <p>Unlimited talk, text and data. Hotspot allowances vary by plan.</p>
      <div className="plans">
        {Object.entries(catalog.plans).map(([k, p]) => (
          <button
            className="tile"
            aria-pressed={active.plan === k}
            key={k}
            onClick={() => update({ plan: k })}
          >
            <strong>{p.name}</strong>
            <small>{p.gb} GB hotspot</small>
            <b>{usd(p.price)}/mo per line</b>
          </button>
        ))}
      </div>
      {active.action !== "plan" && (
        <div className="options card">
          {active.action === "upgrade" && (
            <label>
              Trade-in condition
              <select
                aria-label="Trade-in condition"
                value={active.trade}
                onChange={(e) => update({ trade: e.target.value, promo: false })}
              >
                {Object.entries(catalog.trades).map(([v, n]) => (
                  <option key={v} value={v}>
                    {v === "none"
                      ? "No trade-in"
                      : v + " · " + usd(n / catalog.rules.months) + "/mo bill credit"}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="check">
            <input
              type="checkbox"
              checked={active.promo}
              disabled={!ok}
              onChange={(e) => update({ promo: e.target.checked })}
            />
            <span>
              {code} · {usd(catalog.rules.monthly)}/mo promotional credit
              <small>
                {ok
                  ? `Applies for ${catalog.rules.months} months`
                  : active.action === "upgrade"
                    ? "Requires eligible trade-in and date"
                    : "West stores only, during offer window"}
              </small>
            </span>
          </label>
        </div>
      )}
    </div>
  );
}

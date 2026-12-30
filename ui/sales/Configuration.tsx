// Edits the active line item using device, plan, trade-in and promotion choices.

import { Check, Phone, Smartphone } from "lucide-react";
import type { Data, Customer, Item } from "../types";
import { usd } from "../format";

function DeviceArt({ sku }: { sku: string }) {
  return sku === "own" ? (
    <Smartphone size={46} />
  ) : (
    <div className={"device " + sku}>
      <div />
      <i />
      <i />
      <i />
    </div>
  );
}
export function Configuration({
  customer,
  catalog,
  active,
  action,
  update,
  setLine,
}: {
  customer: Customer;
  catalog: Pick<Data, "actions" | "plans" | "devices" | "trades" | "offers" | "rules">;
  active: Item;
  action: (value: string) => void;
  update: (patch: Partial<Item>) => void;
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
            aria-label="Wireless line"
            value={active.line}
            onChange={(e) => {
              setLine(e.target.value);
              update({ line: e.target.value });
            }}
          >
            {customer.lines.map((l) => (
              <option key={l.id} value={l.id}>
                {l.id} · {l.device} · {l.plan} · {usd(l.monthly)}/mo · {l.status}
              </option>
            ))}
          </select>
        </div>
      )}
      {active.action !== "plan" && (
        <>
          <h2>Choose a device</h2>
          <div className="devices">
            {Object.entries(catalog.devices)
              .filter(([k]) => k !== "own" || active.action === "add")
              .map(([k, v]) => (
                <button
                  key={k}
                  className={active.sku === k ? "tile selected" : "tile"}
                  onClick={() => update({ sku: k })}
                  disabled={v.stock === 0}
                >
                  <div className="art">
                    <DeviceArt sku={k} />
                  </div>
                  <strong>{v.name}</strong>
                  <small>
                    {v.storage}
                    {v.color ? " · " + v.color : ""}
                  </small>
                  <b>
                    {v.stock === 0 ? "Sold out" : v.price ? usd(v.price / 24) + "/mo" : "No charge"}
                  </b>
                  {active.sku === k && <Check className="tick" size={17} />}
                </button>
              ))}
          </div>
        </>
      )}
      <h2>Select a plan</h2>
      <div className="plans">
        {Object.entries(catalog.plans).map(([k, p]) => (
          <button
            className={"tile " + (active.plan === k ? "selected" : "")}
            key={k}
            onClick={() => update({ plan: k })}
          >
            <strong>{k}</strong>
            <small>{p.gb} GB data</small>
            <b>{usd(p.price)}/mo</b>
            {active.plan === k && <Check className="tick" size={17} />}
          </button>
        ))}
      </div>
      {active.action !== "plan" && (
        <div className="options card">
          {active.action === "upgrade" && (
            <label>
              Trade-in estimate
              <select
                aria-label="Trade-in estimate"
                value={active.trade}
                onChange={(e) => update({ trade: e.target.value, promo: false })}
              >
                {Object.entries(catalog.trades).map(([v, n]) => (
                  <option key={v} value={v}>
                    {v === "none" ? "No trade-in" : v + " · " + usd(n) + " over 24 mo"}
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
              {code} · {usd(catalog.rules.monthly)}/mo credit
              <small>
                {ok
                  ? "Applies for 24 months"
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

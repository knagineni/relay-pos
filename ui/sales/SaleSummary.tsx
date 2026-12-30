// Displays the draft cart, estimate and simulation scenario before the user saves a quote.

import { Plus, ArrowRight, SlidersHorizontal, Trash2 } from "lucide-react";
import type { Data, Item, Quote } from "../types";
import { Breakdown } from "./Breakdown";

export function SaleSummary({
  extra,
  quote,
  reason,
  busy,
  save,
  onRemove,
  onAdd,
  onKeepFirst,
  scenario,
  setScenario,
  scenarios,
}: {
  extra: Item[];
  quote: Quote | null;
  reason: string;
  busy: boolean;
  save: () => void;
  onRemove: (index: number) => void;
  onAdd: () => void;
  onKeepFirst: () => void;
  scenario: string;
  setScenario: (value: string) => void;
  scenarios: Data["scenarios"];
}) {
  return (
    <aside>
      <div className="card summary">
        <div className="spread">
          <h2>Sale summary</h2>
          <span className="badge">
            {extra.length + 1} {extra.length === 0 ? "change" : "changes"}
          </span>
        </div>
        {extra.map((x, i) => (
          <button className="remove" key={i} onClick={() => onRemove(i)}>
            <Trash2 size={14} />
            Remove {x.line || "new line"} · {x.plan}
          </button>
        ))}
        {quote ? (
          <Breakdown q={quote} />
        ) : (
          <p className={reason ? "alert" : ""}>{reason || "Checking prices…"}</p>
        )}
        <button className="primary wide" disabled={!quote || busy} onClick={save}>
          Review quote <ArrowRight size={17} />
        </button>
        <button className="text wide" disabled={!quote || extra.length >= 4} onClick={onAdd}>
          <Plus size={16} />
          Add another line
        </button>
        {extra.length > 0 && (
          <button className="text wide" onClick={onKeepFirst}>
            Keep first change only
          </button>
        )}
      </div>
      <label className="scenario">
        <SlidersHorizontal size={17} />
        Scenario
        <select
          value={scenario}
          aria-label="Scenario"
          onChange={(e) => setScenario(e.target.value)}
        >
          {Object.entries(scenarios).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
      </label>
      <div className="hint">
        Synthetic accounts and inventory. All approvals, payments and activations are simulated.
      </div>
    </aside>
  );
}

// Displays the draft cart, estimate and simulation scenario before the user saves a quote.

import { Plus, ArrowRight, SlidersHorizontal, Trash2 } from "lucide-react";
import type { WorkspaceSnapshot, LineChange, QuoteRevision } from "../workspaceTypes";
import { QuoteBreakdown } from "./QuoteBreakdown";

export function OrderEstimate({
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
  catalog,
}: {
  extra: LineChange[];
  quote: QuoteRevision | null;
  reason: string;
  busy: boolean;
  save: () => void;
  onRemove: (index: number) => void;
  onAdd: () => void;
  onKeepFirst: () => void;
  scenario: string;
  setScenario: (value: string) => void;
  catalog: Pick<WorkspaceSnapshot, "scenarios" | "plans" | "actions">;
}) {
  return (
    <aside>
      <div className="card summary">
        <div className="spread">
          <h2>Order estimate</h2>
          <span className="badge">
            {extra.length + 1} {extra.length === 0 ? "change" : "changes"}
          </span>
        </div>
        {extra.map((x, i) => (
          <button className="remove" key={i} onClick={() => onRemove(i)}>
            <Trash2 size={14} />
            Remove {x.line || "new line"} · {catalog.plans[x.plan].name}
          </button>
        ))}
        {quote ? (
          <QuoteBreakdown q={quote} catalog={catalog} />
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
          {Object.entries(catalog.scenarios).map(([k, v]) => (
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

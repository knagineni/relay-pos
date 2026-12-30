// Renders the question form, trace and action for loading a verified proposal into the cart.

import { ArrowRight, Send } from "lucide-react";
import type { WirelessAccount, LineChange, CopilotRun } from "../workspaceTypes";
import { CopilotTrace } from "./CopilotTrace";
import { EquipmentInventory } from "./EquipmentInventory";

export function SalesCopilot({
  customer,
  context,
  engine,
  gemma,
  setGemma,
  query,
  setQuery,
  ask,
  thinking,
  question,
  runs,
  canSell,
  onLoad,
}: {
  customer: WirelessAccount;
  context: string;
  engine: string;
  gemma: boolean;
  setGemma: (v: boolean) => void;
  query: string;
  setQuery: (s: string) => void;
  ask: (text: string) => void;
  thinking: boolean;
  question: string;
  runs: CopilotRun[];
  canSell: boolean;
  onLoad: (rows: LineChange[], run: string) => void;
}) {
  return (
    <>
      <div className="spread">
        <b>{customer.name}</b>
        <label className="check">
          <input type="checkbox" checked={gemma} onChange={(e) => setGemma(e.target.checked)} />
          Use Gemma 4
        </label>
      </div>
      <small>
        {context} · Read-only tools · {engine} · {gemma ? "Gemma 4 requested" : "Rules only"}
      </small>
      <form
        className="question"
        onSubmit={(e) => {
          e.preventDefault();
          ask(query);
        }}
      >
        <textarea
          aria-label="Copilot question"
          data-initial-focus
          rows={3}
          value={query}
          maxLength={500}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Upgrade equipment with 50 GB hotspot under $90…"
        />
        <button className="primary" disabled={thinking || !query.trim()}>
          <Send size={16} />
          Ask
        </button>
      </form>
      <div className="chips">
        {[
          "Upgrade equipment with 50 GB hotspot under $90",
          "Upgrade equipment, trade in and add a line under $150",
          "Explain my bill",
          "Add a line with BYOD",
          "Check upgrade eligibility",
          "Show inventory",
        ].map((s) => (
          <button key={s} disabled={thinking} onClick={() => ask(s)}>
            {s}
          </button>
        ))}
      </div>
      {thinking && <p>Checking {question}…</p>}
      {runs.map((r, index) => (
        <section className="answer" key={r.id}>
          <strong>{r.question}</strong>
          <p>{r.reply}</p>
          <EquipmentInventory items={r.inventory} />
          {index === 0 && canSell && !!r.proposal?.length && (
            <button
              className="primary"
              disabled={thinking}
              onClick={() => {
                onLoad(r.proposal!, r.id);
              }}
            >
              Load proposed order <ArrowRight size={16} />
            </button>
          )}
          {r.evidence?.map((e) => (
            <details key={e.code}>
              <summary>
                {e.code} · {e.title}
              </summary>
              {e.body}
            </details>
          ))}
          <CopilotTrace run={r} />
        </section>
      ))}
    </>
  );
}

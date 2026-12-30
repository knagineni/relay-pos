// Renders the question form, trace and action for loading a verified proposal into the cart.

import { ArrowRight, Send } from "lucide-react";
import type { Customer, Item, Run } from "../types";
import { Trace } from "./Trace";
import { InventoryTable } from "./InventoryTable";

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
  customer: Customer;
  context: string;
  engine: string;
  gemma: boolean;
  setGemma: (v: boolean) => void;
  query: string;
  setQuery: (s: string) => void;
  ask: (text: string) => void;
  thinking: boolean;
  question: string;
  runs: Run[];
  canSell: boolean;
  onLoad: (rows: Item[], run: string) => void;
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
          autoFocus
          rows={3}
          value={query}
          maxLength={500}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Upgrade my phone with 30 GB under $80…"
        />
        <button className="primary" disabled={thinking || !query.trim()}>
          <Send size={16} />
          Ask
        </button>
      </form>
      <div className="chips">
        {[
          "Upgrade with 30 GB under $80",
          "Upgrade, trade in and add a new line below $150",
          "Explain my bill",
          "Add a line with my own phone",
          "Check eligibility",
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
          <InventoryTable items={r.inventory} />
          {index === 0 && canSell && !!r.proposal?.length && (
            <button
              className="primary"
              disabled={thinking}
              onClick={() => {
                onLoad(r.proposal!, r.id);
              }}
            >
              Load proposed cart <ArrowRight size={16} />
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
          <Trace run={r} />
        </section>
      ))}
    </>
  );
}

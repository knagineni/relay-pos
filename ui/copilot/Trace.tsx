import type { Run } from "../types";

export function Trace({ run }: { run: Run }) {
  return (
    <details className="trace">
      <summary>
        {run.engine} · {run.planner} · {run.trace.at(-1)?.ms} ms
      </summary>
      {run.trace.map((l, i) => (
        <div key={i}>
          <b>{l.node}</b> {l.detail} <small>{l.ms} ms</small>
        </div>
      ))}
    </details>
  );
}

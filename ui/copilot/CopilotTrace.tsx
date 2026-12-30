// Displays the planner, workflow engine and timed steps from a saved Copilot run.

import type { CopilotRun } from "../workspaceTypes";

export function CopilotTrace({ run }: { run: CopilotRun }) {
  return (
    <details className="trace">
      <summary>
        {run.engine} · {run.planner} · {run.duration_ms ?? run.trace.at(-1)?.ms} ms
        {run.status && run.status !== "completed" && " · " + run.status.replaceAll("_", " ")}
      </summary>
      {run.tool_attempts !== undefined && <small>Tool attempts: {run.tool_attempts}</small>}
      {run.trace.map((l, i) => (
        <div key={i}>
          <b>{l.node}</b> {l.detail} <small>{l.ms} ms</small>
        </div>
      ))}
    </details>
  );
}

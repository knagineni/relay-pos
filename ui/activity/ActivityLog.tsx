// Switches between Copilot run traces and audit events returned in the store snapshot.

import type { CopilotRun, AuditEvent } from "../workspaceTypes";
import { stamp, state } from "../format";
import { CopilotTrace } from "../copilot/CopilotTrace";
import { EquipmentInventory } from "../copilot/EquipmentInventory";

export function ActivityLog({
  events,
  traces,
  showRuns,
  show,
}: {
  events: AuditEvent[];
  traces: CopilotRun[];
  showRuns: boolean;
  show: (v: boolean) => void;
}) {
  return (
    <>
      <div className="tools">
        <button className={showRuns ? "primary" : "secondary"} onClick={() => show(true)}>
          Agent runs
        </button>
        <button className={!showRuns ? "primary" : "secondary"} onClick={() => show(false)}>
          Transaction log
        </button>
      </div>
      {showRuns ? (
        traces.length ? (
          traces.map((r) => (
            <div className="card run" key={r.id}>
              <small>
                {r.account} · {stamp(r.time)} · {r.intent}
              </small>
              <h3>{r.question}</h3>
              <p>{r.reply}</p>
              <EquipmentInventory items={r.inventory} />
              <CopilotTrace run={r} />
            </div>
          ))
        ) : (
          <div className="empty">Ask the sales copilot to see tool calls here.</div>
        )
      ) : (
        <div className="card run">
          {events.length
            ? events.map((e, i) => (
                <div key={i} className="log">
                  <small>
                    {stamp(e.time)} · {e.sale}
                  </small>
                  <b>{state(e.kind)}</b>
                  <span>{e.note}</span>
                </div>
              ))
            : "No transactions yet."}
        </div>
      )}
    </>
  );
}

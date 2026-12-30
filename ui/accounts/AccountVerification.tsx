// Shows the customer-code form and the local pilot instructions for obtaining a code.

import { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { isLocal } from "../workspaceApi";

export function AccountVerification({
  account,
  busy,
  codeAccepted,
  onVerify,
}: {
  account: string;
  busy: boolean;
  codeAccepted: boolean;
  onVerify: (code: string) => void;
}) {
  const [code, setCode] = useState("");
  if (codeAccepted)
    return (
      <section className="card verification">
        <h2>
          <ShieldCheck size={20} /> Code accepted
        </h2>
        <p>Finish loading {account} without entering another code.</p>
        <button className="primary wide" disabled={busy} onClick={() => onVerify("")}>
          {busy ? "Loading account…" : "Retry loading account"}
        </button>
      </section>
    );
  return (
    <form
      className="card verification"
      onSubmit={(event) => {
        event.preventDefault();
        onVerify(code.trim());
      }}
    >
      <h2>
        <ShieldCheck size={20} /> Verify account holder
      </h2>
      <p>
        Enter the one-time code for {account} from the demo customer console. Codes expire after
        five minutes.
      </p>
      {isLocal && /^AC-[a-zA-Z0-9-]+$/.test(account) && (
        <details>
          <summary>How to get a demo code</summary>
          <p>
            Keep the pilot running. Open another terminal in the relay-pos folder, activate the same
            Python environment, and run this command. Paste the new code below.
          </p>
          <code>python -m relay.demo code {account}</code>
        </details>
      )}
      <label>
        Demo code
        <input
          required
          disabled={busy}
          type="password"
          autoComplete="one-time-code"
          value={code}
          maxLength={40}
          onChange={(event) => setCode(event.target.value)}
        />
      </label>
      <button className="primary wide" disabled={busy || !code.trim()}>
        Verify account
      </button>
    </form>
  );
}

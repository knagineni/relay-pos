import { useEffect, useRef, useState } from "react";
import { workspaceRequest } from "../workspaceApi";
import type { CopilotRun, WirelessOrder } from "../workspaceTypes";

export function useSalesCopilot(enabled: boolean, account: string, runs: CopilotRun[]) {
  const [query, setQuery] = useState("");
  const [question, setQuestion] = useState("");
  const [thinking, setThinking] = useState(false);
  const [diagnosis, setDiagnosis] = useState("");
  const [gemmaChoice, setGemma] = useState<boolean | null>(null);
  const [gemmaAvailable, setGemmaAvailable] = useState(false);
  const requestedLine = useRef<{ account: string; line: string } | null>(null);

  useEffect(() => {
    if (!enabled) return;
    let active = true;
    workspaceRequest<{ available: boolean }>("gemma")
      .then(({ available }) => {
        if (active) setGemmaAvailable(available);
      })
      .catch(() => {
        if (active) setGemmaAvailable(false);
      });
    return () => {
      active = false;
    };
  }, [enabled]);

  const gemma = gemmaChoice ?? gemmaAvailable;

  async function ask(
    text: string,
    target: WirelessOrder | undefined,
    refresh: (account: string) => Promise<unknown>,
  ) {
    const selectedAccount = target?.account || account;
    const line = requestedLine.current;
    setQuestion(text);
    setThinking(true);
    setQuery("");
    setDiagnosis(target?.id || "");
    try {
      await workspaceRequest("assist", {
        account: selectedAccount,
        sale: target?.id || null,
        line: line?.account === selectedAccount ? line.line : "",
        question: text,
        previous_run: target ? undefined : runs[0]?.id,
        gemma,
      });
      await refresh(selectedAccount);
    } finally {
      setThinking(false);
    }
  }

  function clear() {
    requestedLine.current = null;
    setQuery("");
    setDiagnosis("");
  }

  return {
    query,
    setQuery,
    question,
    thinking,
    diagnosis,
    setDiagnosis,
    gemma,
    setGemma,
    ask,
    clear,
    selectLine: (line: string) => {
      requestedLine.current = { account, line };
    },
  };
}

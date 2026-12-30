import { useEffect, useMemo, useRef, useState } from "react";
import { workspaceRequest } from "../workspaceApi";
import type { CartDraft, WirelessAccount, LineChange, QuoteRevision } from "../workspaceTypes";

const EMPTY_LINE = { plan: "Plus", sku: "air", promo: false, trade: "none" };

function newCheckoutKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(12));
  return (
    "S-" +
    Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("")
  );
}

export function useCartDraft(
  account: string,
  customer: WirelessAccount | undefined,
  canSell: boolean,
  saleCount?: number,
) {
  const [selectedLine, selectLine] = useState("L001-1");
  const [active, setActive] = useState<LineChange>({
    ...EMPTY_LINE,
    action: "upgrade",
    line: "L001-1",
    sku: "arc",
  });
  const [extra, setExtra] = useState<LineChange[]>([]);
  const [scenario, setScenario] = useState("normal");
  const [quote, setQuote] = useState<QuoteRevision | null>(null);
  const [estimateError, setEstimateError] = useState("");
  const proposal = useRef<{ run: string; items: string } | null>(null);
  const checkoutKey = useRef<{ cart: string; key: string } | null>(null);
  const draft = useMemo<CartDraft>(
    () => ({ account, scenario, items: [...extra, active] }),
    [account, scenario, extra, active],
  );
  const signature = JSON.stringify(draft);
  const canEstimate = canSell && !!customer && !customer.masked;
  const customerVersion = customer?.version;

  useEffect(() => {
    if (checkoutKey.current?.cart !== signature) checkoutKey.current = null;
    setQuote(null);
    setEstimateError("");
    if (!canEstimate) return;

    // Cart edits are debounced, and superseded estimates cannot overwrite the current one.
    let current = true;
    const timer = setTimeout(async () => {
      try {
        const estimate = await workspaceRequest<QuoteRevision>("estimate", draft);
        if (current) setQuote(estimate);
      } catch (error) {
        if (current) setEstimateError((error as Error).message);
      }
    }, 90);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [draft, signature, canEstimate, customerVersion, saleCount]);

  function reset(nextCustomer: WirelessAccount, startOnAdd = false) {
    const line = nextCustomer.lines[0]?.id || "";
    proposal.current = null;
    checkoutKey.current = null;
    selectLine(line);
    setExtra([]);
    setScenario("normal");
    setActive({
      ...EMPTY_LINE,
      action: startOnAdd || !line ? "add" : "upgrade",
      line: startOnAdd ? "" : line,
    });
  }

  function changeAction(action: string) {
    const line = customer?.lines.find(
      (candidate) => candidate.id === selectedLine,
    );
    setActive({
      ...EMPTY_LINE,
      action,
      line: action === "add" ? "" : selectedLine,
      sku: action === "plan" ? "own" : "air",
      plan: action === "plan" && line?.plan === "Plus" ? "Core" : "Plus",
    });
  }

  function keepFirst() {
    const first = extra[0];
    if (!first) return;
    setExtra([]);
    setActive(first);
    if (first.line) selectLine(first.line);
  }

  function loadProposal(rows: LineChange[], run: string) {
    // The last item becomes the active editor row. Earlier items stay in the cart.
    proposal.current = { run, items: JSON.stringify(rows) };
    checkoutKey.current = null;
    setExtra(rows.slice(0, -1));
    setActive(rows[rows.length - 1]);
    if (rows[0].line) selectLine(rows[0].line);
    setScenario("normal");
  }

  function completeCheckout() {
    checkoutKey.current = null;
    setExtra([]);
    setScenario("normal");
  }

  function submission() {
    // Retries of the same cart reuse the same sale key.
    if (checkoutKey.current?.cart !== signature) {
      checkoutKey.current = { cart: signature, key: newCheckoutKey() };
    }
    const source = proposal.current;
    const run =
      source?.items === JSON.stringify(draft.items) ? source.run : undefined;
    return { draft, key: checkoutKey.current.key, run };
  }

  return {
    selectedLine,
    selectLine,
    active,
    update: (patch: Partial<LineChange>) =>
      setActive((item) => ({ ...item, ...patch })),
    changeAction,
    extra,
    remove: (index: number) =>
      setExtra((items) => items.filter((_, position) => position !== index)),
    add: () => {
      setExtra((items) => [...items, active]);
      changeAction("add");
    },
    keepFirst,
    scenario,
    setScenario,
    quote,
    estimateError,
    reset,
    loadProposal,
    completeCheckout,
    submission,
  };
}

import { useEffect, useState } from "react";
import { api } from "../api";
import type { Cart, Sale } from "../types";

export function useCheckout({
  orderOpen,
  showOrder,
  refreshStore,
  reportError,
}: {
  orderOpen: boolean;
  showOrder: () => void;
  refreshStore: () => Promise<unknown>;
  reportError: (message: string) => void;
}) {
  const [sale, setSale] = useState<Sale | null>(null);
  const [agreed, agree] = useState(false);
  const saleId = sale?.id;
  const processing = sale?.state === "PROCESSING";

  useEffect(() => {
    if (!saleId || !processing || !orderOpen) return;
    // A Temporal checkout can return while its worker is still processing the order.
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const current = await api<Sale>("sales/" + saleId);
        if (!active) return;
        setSale(current);
        if (current.state !== "PROCESSING") {
          await refreshStore();
          return;
        }
      } catch (error) {
        if (active) reportError((error as Error).message);
      }
      if (active) timer = setTimeout(poll, 1500);
    };
    timer = setTimeout(poll, 1500);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [saleId, processing, orderOpen, refreshStore, reportError]);

  async function open(id: string) {
    setSale(await api<Sale>("sales/" + id));
    agree(false);
    showOrder();
  }

  async function save(submission: { draft: Cart; key: string; run?: string }) {
    const saved = await api<Sale>("quotes", submission);
    await open(saved.id);
    await refreshStore();
  }

  async function decide(decision: "approve" | "decline" | "recover") {
    if (!sale) return;
    const path = "sales/" + sale.id;
    const decided =
      decision === "recover"
        ? await api<Sale>(path + "/recover", {})
        : await api<Sale>(path + "/decision", {
            decision,
            version: sale.quote.revision,
            consent: agreed,
          });
    agree(false);
    await open(decided.id);
    await refreshStore();
    return decided;
  }

  function clear() {
    setSale(null);
    agree(false);
  }

  return { sale, agreed, agree, open, save, decide, clear };
}

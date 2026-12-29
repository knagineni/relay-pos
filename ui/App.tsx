import { X, Check, TriangleAlert, Radio } from "lucide-react";
import { Drawer, type Overlay } from "./layout/Drawer";
import { Navigation, PageHeading } from "./layout/Navigation";
import type { Data, Customer, Item, Quote, Sale } from "./types";
import { useState, useEffect, useRef } from "react";
import { pending } from "./orders/Status";
import { Verification } from "./customers/Verification";
import { api, setVerification } from "./api";
import { Configuration } from "./sales/Configuration";
import { SaleSummary } from "./sales/SaleSummary";
import { Profile } from "./customers/Profile";
import { CustomerSearch } from "./customers/CustomerSearch";
import { NewAccount } from "./customers/NewAccount";
import { OrderDetails } from "./orders/OrderDetails";
import { Orders } from "./orders/Orders";
import { Support } from "./orders/Support";
import { ActivityLog } from "./activity/ActivityLog";
import { SalesCopilot } from "./copilot/SalesCopilot";

const newSaleKey = () =>
  "S-" +
  Array.from(crypto.getRandomValues(new Uint8Array(12)), (x) =>
    x.toString(16).padStart(2, "0"),
  ).join("");
export function App() {
  const proposal = useRef<{ run: string; items: string } | null>(null);
  const copilotLine = useRef<{ account: string; line: string } | null>(null);
  const [data, setData] = useState<Data | null>(null),
    [tab, setTab] = useState(0),
    [pendingAccount, setPendingAccount] = useState(""),
    [customerId, setCustomerId] = useState("AC-1001");
  const [overlay, setOverlay] = useState<Overlay | "">(""),
    [filter, setFilter] = useState(""),
    [accountName, setName] = useState(""),
    [region, setRegion] = useState("WEST");
  const [line, setLine] = useState("L001-1"),
    [active, setActive] = useState<Item>({
      action: "upgrade",
      line: "L001-1",
      plan: "Plus",
      sku: "arc",
      promo: false,
      trade: "none",
    });
  const [extra, setExtra] = useState<Item[]>([]),
    [scenario, setScenario] = useState("normal");
  const [quote, setQuote] = useState<Quote | null>(null),
    [reason, setReason] = useState(""),
    [sale, setSale] = useState<Sale | null>(null);
  const [agreed, setAgreed] = useState(false),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState(""),
    [err, setErr] = useState("");
  const [query, setQuery] = useState(""),
    [gemmaChoice, setGemma] = useState<boolean | null>(null),
    [gemmaAvailable, setGemmaAvailable] = useState(false),
    [thinking, setThinking] = useState(false),
    [question, setQuestion] = useState("");
  const [diagnosis, setDiagnosis] = useState(""),
    [showRuns, setShowRuns] = useState(true),
    [onlyPending, setOnlyPending] = useState(false);
  const requestKey = useRef(""),
    lastCart = useRef(""),
    seq = useRef(0);
  const reload = async (account = customerId) => {
    const r = await api<Data>(account === "AC-1001" ? "store" : "store?account=" + encodeURIComponent(account));
    setData(r);
    return r;
  };
  useEffect(() => {
    reload().catch((e) => setErr(e.message));
  }, []);
  const customer = data?.customers.find((c) => c.id === customerId);
  const canUseCopilot = data?.staff.permissions.includes("assist") && data.engine !== "Disabled";
  useEffect(() => {
    if (!canUseCopilot) return;
    api<{ available: boolean }>("gemma")
      .then((status) => setGemmaAvailable(status.available))
      .catch(() => setGemmaAvailable(false));
  }, [canUseCopilot]);
  const gemma = gemmaChoice ?? gemmaAvailable;
  const cart = { account: customerId, scenario, items: [...extra, active] },
    signature = JSON.stringify(cart);
  useEffect(() => {
    let live = true;
    if (lastCart.current !== signature) {
      requestKey.current = newSaleKey();
      lastCart.current = signature;
    }
    setQuote(null);
    setReason("");
    if (!customer || customer.masked || !data?.staff.permissions.includes("sell")) return;
    const id = setTimeout(
      () =>
        api<Quote>("estimate", cart)
          .then((q) => {
            if (live) setQuote(q);
          })
          .catch((e) => {
            if (live) setReason(e.message);
          }),
      90,
    );
    return () => {
      live = false;
      clearTimeout(id);
    };
  }, [signature, customer?.version, data?.sales.length]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 4500);
    return () => clearTimeout(timer);
  }, [notice]);
  function close() {
    setOverlay("");
    setErr("");
    setAgreed(false);
    setFilter("");
  }
  useEffect(() => {
    function esc(e: KeyboardEvent) {
      if (e.key === "Escape" && !busy) close();
    }
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [busy]);
  const act = async (fn: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setErr("");
    try {
      await fn();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    if (!data?.verifiedUntil) return;
    const timer = setTimeout(
      () => location.reload(),
      Math.max(0, data.verifiedUntil * 1000 - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [data?.verifiedUntil]);

  useEffect(() => {
    if (sale?.state !== "PROCESSING" || overlay !== "order") return;
    let live = true;
    const timer = setInterval(async () => {
      try {
        const current = await api<Sale>("sales/" + sale.id);
        if (!live) return;
        setSale(current);
        if (current.state !== "PROCESSING") await reload();
      } catch (error) {
        if (live) setErr((error as Error).message);
      }
    }, 1500);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [sale?.id, sale?.state, overlay]);

  if (!data || !customer)
    return (
      <div className="loader">
        <Radio /> {err || "Loading store…"}{" "}
        {err && <button onClick={() => location.reload()}>Retry</button>}
      </div>
    );
  const canSell = data.staff.permissions.includes("sell");
  const canAssist =
    data.staff.permissions.includes("assist") && data.engine !== "Disabled" && !customer.masked;
  const pick = (nextCustomer: Customer) => {
    proposal.current = null;
    copilotLine.current = null;
    setCustomerId(nextCustomer.id);
    setScenario("normal");
    setExtra([]);
    setSale(null);
    setTab(0);
    close();
    setQuery("");
    setDiagnosis("");
    const l = nextCustomer.lines[0]?.id || "";
    setLine(l);
    requestKey.current = newSaleKey();
    setActive({
      action: l ? "upgrade" : "add",
      line: l,
      sku: "air",
      plan: "Plus",
      trade: "none",
      promo: false,
    });
  };
  const update = (patch: Partial<Item>) => setActive({ ...active, ...patch });
  const action = (a: string) => {
    const l = customer.lines.find((x) => x.id === line);
    setActive({
      action: a,
      line: a === "add" ? "" : line,
      sku: a === "plan" ? "own" : "air",
      plan: a === "plan" && l?.plan === "Plus" ? "Core" : "Plus",
      promo: false,
      trade: "none",
    });
  };
  const openSale = async (sid: string) => {
    setSale(await api<Sale>("sales/" + sid));
    setAgreed(false);
    setOverlay("order");
  };
  const save = () =>
    act(async () => {
      const source = proposal.current;
      const run = source && source.items === JSON.stringify(cart.items) ? source.run : undefined;
      const s = await api<Sale>("quotes", { draft: cart, key: requestKey.current, run });
      await openSale(s.id);
      await reload();
    });
  const decide = (decision: string) =>
    act(async () => {
      if (!sale) return;
      const s =
        decision === "recover"
          ? await api<Sale>("sales/" + sale.id + "/recover", {})
          : await api<Sale>("sales/" + sale.id + "/decision", {
              decision,
              version: sale.quote.revision,
              consent: agreed,
            });
      setAgreed(false);
      await openSale(s.id);
      await reload();
      if (s.state === "AWAITING_APPROVAL")
        setNotice("The price changed. Review the revised quote.");
      else {
        setTab(1);
        requestKey.current = newSaleKey();
        setExtra([]);
        setScenario("normal");
        setOnlyPending(false);
        setFilter("");
      }
    });
  const ask = async (text: string, target?: Sale) => {
    if (thinking || !text.trim()) return;
    const id = ++seq.current;
    setErr("");
    setQuestion(text);
    setThinking(true);
    setQuery("");
    setDiagnosis(target?.id || "");
    setOverlay("copilot");
    if (target && target.account !== customerId) {
      setCustomerId(target.account);
      setLine(data.customers.find((u) => u.id === target.account)?.lines[0]?.id || "");
      setExtra([]);
      setActive({ action: "add", line: "", sku: "air", plan: "Plus", trade: "none", promo: false });
      setScenario("normal");
    }
    try {
      await api("assist", {
        account: target?.account || customerId,
        sale: target?.id || null,
        line: copilotLine.current?.account === customerId ? copilotLine.current.line : "",
        question: text,
        previous_run: target ? undefined : runs[0]?.id,
        gemma,
      });
      await reload(target?.account || customerId);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      if (id === seq.current) setThinking(false);
    }
  };
  const issues = data.sales.filter((s) => pending.includes(s.state));
  const runs = data.traces.filter((r) => r.account === customerId);
  const openChat = () => {
    setDiagnosis("");
    setOverlay("copilot");
    setErr("");
  };

  const onOpen = (id: string) => act(() => openSale(id));
  const verifyCustomer = (code: string) =>
    act(async () => {
      // A successful verification consumes the code even if the next read fails.
      if (pendingAccount !== customer.id) {
        const result = await api<{ verification: string }>("verify", {
          account: customer.id,
          code,
        });
        setVerification(result.verification);
        setPendingAccount(customer.id);
      }
      const snapshot = await reload();
      setPendingAccount("");
      const verified = snapshot.customers.find((c) => c.id === customer.id);
      if (!verified || verified.masked) throw new Error("Request a fresh demo code and try again.");
      pick(verified);
      if (!canSell) setTab(data.staff.role === "support" ? 2 : 1);
    });
  const onCreate = () =>
    act(async () => {
      const a = await api<Customer>("customers", { name: accountName, region });
      await reload();
      pick(a);
      setName("");
    });
  const loadProposal = (rows: Item[], run: string) => {
    proposal.current = { run, items: JSON.stringify(rows) };
    setExtra(rows.slice(0, -1));
    setActive(rows[rows.length - 1]);
    if (rows[0].line) {
      setLine(rows[0].line);
      copilotLine.current = { account: customerId, line: rows[0].line };
    }
    setScenario("normal");
    setTab(0);
    close();
    requestKey.current = newSaleKey();
  };
  return (
    <>
      <Navigation
        staff={data.staff}
        tab={tab}
        issueCount={issues.length}
        onNavigate={(n) => {
          setTab(n);
          close();
          setOnlyPending(false);
        }}
      />
      <main>
        <PageHeading tab={tab} openChat={openChat} storeId={data.storeId} canAssist={canAssist} />
        {tab === 0 && (
          <>
            <Profile customer={customer} setOverlay={setOverlay} canSell={canSell} />
            {customer.masked ? (
              <Verification
                key={customer.id}
                account={customer.id}
                busy={busy}
                codeAccepted={pendingAccount === customer.id}
                onVerify={verifyCustomer}
              />
            ) : !canSell ? (
              <p>Account verified. Open Orders or Support to investigate transactions.</p>
            ) : (
              <div className="workspace">
                <Configuration
                  customer={customer}
                  catalog={data}
                  active={active}
                  action={action}
                  update={update}
                  setLine={(selected) => {
                    setLine(selected);
                    copilotLine.current = { account: customerId, line: selected };
                  }}
                />
                <SaleSummary
                  extra={extra}
                  quote={quote}
                  reason={reason}
                  busy={busy}
                  save={save}
                  onRemove={(i) => setExtra(extra.filter((_, j) => j !== i))}
                  onAdd={() => {
                    setExtra([...extra, active]);
                    action("add");
                  }}
                  onKeepFirst={() => {
                    const first = extra[0];
                    setExtra([]);
                    setActive(first);
                    if (first.line) setLine(first.line);
                  }}
                  scenario={scenario}
                  setScenario={setScenario}
                  scenarios={data.scenarios}
                />
              </div>
            )}
          </>
        )}
        {tab === 1 && (
          <Orders
            sales={data.sales}
            filter={filter}
            setFilter={setFilter}
            onlyPending={onlyPending}
            only={setOnlyPending}
            onRefresh={() =>
              act(async () => {
                await reload();
              })
            }
            onOpen={onOpen}
          />
        )}
        {tab === 2 && (
          <Support
            sales={data.sales}
            issues={issues}
            onOpen={onOpen}
            onSimulate={() => {
              setTab(0);
              setScenario("activation");
              setNotice("Activation failure selected. Use an eligible line.");
            }}
          />
        )}
        {tab === 3 && <iframe title="Policy search" src="/policies"></iframe>}

        {tab === 4 && (
          <ActivityLog
            traces={data.traces}
            events={data.events}
            showRuns={showRuns}
            show={setShowRuns}
          />
        )}
        <footer>
          {data.ledger} · {data.executor} · {data.engine} ·{" "}
          {data.mode === "postgres"
            ? "BGE + PostgreSQL"
            : data.mode === "lite"
              ? "BGE + SQLite"
              : "Keyword preview"}{" "}
          <span>Independent retail simulator</span>
        </footer>
      </main>
      {overlay && (
        <Drawer overlay={overlay} sale={sale} busy={busy} close={close}>
          {overlay === "customers" && (
            <CustomerSearch
              canSell={canSell}
              customers={data.customers}
              filter={filter}
              setFilter={setFilter}
              onNew={() => setOverlay("new")}
              pick={pick}
            />
          )}
          {overlay === "new" && (
            <NewAccount
              busy={busy}
              accountName={accountName}
              setName={setName}
              region={region}
              setRegion={setRegion}
              onCreate={onCreate}
            />
          )}
          {overlay === "order" && sale && (
            <OrderDetails
              canSell={canSell}
              canAssist={canAssist}
              canRecover={data.staff.permissions.includes("recover")}
              sale={sale}
              scenarios={data.scenarios}
              busy={busy}
              thinking={thinking}
              agreed={agreed}
              agree={setAgreed}
              decide={decide}
              onLater={() => {
                close();
                setTab(1);
              }}
              onExplain={() => ask("Diagnose order " + sale.id, sale)}
            />
          )}
          {overlay === "copilot" && (
            <SalesCopilot
              customer={customer}
              context={diagnosis || line || "New account"}
              engine={data.engine}
              gemma={gemma}
              setGemma={setGemma}
              query={query}
              setQuery={setQuery}
              ask={ask}
              thinking={thinking}
              question={question}
              runs={runs}
              canSell={canSell}
              onLoad={loadProposal}
            />
          )}
        </Drawer>
      )}
      {(notice || err) && (
        <button
          role="status"
          className="toast"
          onClick={() => {
            setErr("");
            setNotice("");
          }}
        >
          {err ? <TriangleAlert size={17} /> : <Check size={17} />}
          {err || notice}
          <X size={15} />
        </button>
      )}
    </>
  );
}
